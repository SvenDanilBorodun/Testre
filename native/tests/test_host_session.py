# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The address the window goes to, the account's one host, and what the window says (spec C, C4-12; acceptance 1, 4, 13)."""

from __future__ import annotations

import ast
import ctypes
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.parse

import pytest

NATIVE = Path(__file__).resolve().parents[1]
REPO = NATIVE.parent
REACT = REPO / "physical_ai_tools" / "physical_ai_manager" / "src"
sys.path[:0] = [str(NATIVE / "tests" / "tools"), str(NATIVE / "host"), str(NATIVE / "engine")]
import fake_dll  # noqa: E402
import product_path  # noqa: E402
from edubotics_host import machine as m, session, single_instance, texts_de  # noqa: E402
from edubotics_proc import internal_zone  # noqa: E402

pytestmark = pytest.mark.depsfree


# ── the address ──────────────────────────────────────────────────────────────────────────────────────────────

def parts_of(url: str) -> tuple:
    """``(origin, key, the path and the words of the page after the 303)``."""
    split = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(split.query, strict_parsing=True)
    assert split.path == "/__session" and set(query) == {"k", "next"} and url.index("k=") < url.index("next=")
    after = urllib.parse.urlsplit(query["next"][0])
    assert after.path == "/"
    return f"{split.scheme}://{split.netloc}", query["k"][0], dict(urllib.parse.parse_qsl(after.query, strict_parsing=True))


def test_an_address_has_the_newest_key_and_what_the_page_reads():
    ours = session.Session("3.1.0")
    key = ours.new_key()
    origin, given, said = parts_of(ours.url(29200))
    assert (origin, given) == ("http://127.0.0.1:29200", key) and said["_v"] == "3.1.0" and len(said["fresh"]) == 32
    assert re.fullmatch(internal_zone.SECRET_PATTERN, key), "the station takes only such a one"
    second = ours.new_key()
    assert parts_of(ours.url(29201))[:2] == ("http://127.0.0.1:29201", second) and second != key


def test_a_key_is_good_for_one_address():
    ours = session.Session("3.1.0")
    with pytest.raises(RuntimeError):
        ours.url(29200)
    ours.new_key()
    ours.url(29200)
    with pytest.raises(RuntimeError):
        ours.url(29200)


def fresh_of(ours) -> str:
    ours.new_key()
    return parts_of(ours.url(1))[2].get("fresh", "")


def test_the_word_that_forgets_the_last_student_goes_along_until_the_page_has(tmp_path):
    """D11. A page that broke before it scrubbed gets it again, or the last student's sign-in lives on; one that did, never
    again in this start, or the student who works is signed out. The next start has another word."""
    ours = session.Session("3.1.0")
    word = fresh_of(ours)
    for latch in (None, "", "another start's", word[:-1]):
        ours.page_said(latch)
        assert fresh_of(ours) == word
    ours.page_said(word)
    assert fresh_of(ours) == "" and fresh_of(session.Session("3.1.0")) not in ("", word)


def test_the_page_reads_it_as_it_is_written():
    source = (REACT / "utils" / "bootScrub.js").read_text("utf-8")
    key = re.search(r"BOOT_SCRUB_KEY = '([^']+)'", source).group(1)
    assert session.LATCH == f"sessionStorage.getItem('{key}')" and "sessionStorage.setItem(BOOT_SCRUB_KEY" in source
    assert "BOOT_SCRUB_PARAM = 'fresh'" in source


# ── one host ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_lock_is_one_process_s_and_ends_with_it(tmp_path):
    path = tmp_path / "run" / "host.lock"
    ours = single_instance.HostLock(path)
    assert ours.take() and ours.take()
    code = product_path.CODE + "from pathlib import Path\n" \
           "from edubotics_host.single_instance import HostLock\nlock = HostLock(Path(sys.argv[1])); print(lock.take(), flush=True)\n" \
           "sys.stdin.read()"

    def other():
        return subprocess.Popen([sys.executable, "-c", code, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    second = other()
    assert second.communicate("", timeout=60)[0] == "False\n"
    ours.over()
    third = other()
    assert third.stdout.readline() == "True\n"
    assert not ours.take(), "it lives"
    third.kill()
    third.wait(60)
    third.stdin.close(), third.stdout.close()
    assert ours.take() and ours.last_ended_badly, "however it ended"
    ours.over()
    assert ours.take() and not ours.last_ended_badly
    ours.over()


def test_a_lock_that_cannot_be_made_says_so(tmp_path):
    (tmp_path / "run").write_text("no folder")
    with pytest.raises(OSError):
        single_instance.HostLock(tmp_path / "run" / "host.lock").take()


class User32(fake_dll.FakeDll):
    """One window of ours, that answers ``answers``; ``None``: it hangs."""

    def __init__(self, answers, comes_after: int = 0) -> None:
        self.answers, self.looks, self.did = answers, comes_after, []

    def do_FindWindowW(self, name, title):
        assert (name, title) == (single_instance.WINDOW_CLASS, None)
        self.looks -= 1
        return None if self.looks >= 0 else 0x7FFB_0000_0042

    def do_RegisterWindowMessageW(self, name):
        assert name == single_instance.SHOW_MESSAGE
        return 0xC123

    def do_GetWindowThreadProcessId(self, window, process):
        ctypes.c_uint32.from_address(process).value = 4711
        return 1

    def do_AllowSetForegroundWindow(self, process):
        self.did.append(("allow", process))
        return 1

    def do_SendMessageTimeoutW(self, window, message, wparam, lparam, flags, milliseconds, answer):
        assert (window, message, flags) == (0x7FFB_0000_0042, 0xC123, 2) and self.did == [("allow", 4711)], "or Windows only blinks"
        if self.answers is None:
            return 0
        ctypes.c_size_t.from_address(answer).value = self.answers
        return 1

    def do_SetForegroundWindow(self, window):
        self.did.append(("front", window))
        return 1


@pytest.mark.parametrize("answers, says, itself", [
    (single_instance.SHOWN, single_instance.SHOWN, False), (single_instance.CLOSING, single_instance.CLOSING, False),
    (None, 0, True), (0, 0, False), (77, 0, False)])
def test_the_second_start_finds_the_window(monkeypatch, answers, says, itself):
    dll = User32(answers, comes_after=2).install(monkeypatch)
    monkeypatch.setattr(single_instance.sys, "platform", "win32")
    monkeypatch.setattr(single_instance, "POLL_S", 0.001)
    assert single_instance.show_the_other() == says and (("front", 0x7FFB_0000_0042) in dll.did) == itself


def test_no_window_is_none(monkeypatch):
    User32(1, comes_after=10 ** 9).install(monkeypatch)
    monkeypatch.setattr(single_instance.sys, "platform", "win32")
    assert single_instance.show_the_other(0.05) == 0


@pytest.mark.parametrize("error, taken", [(0, False), (183, True), (5, True)])
def test_the_mutex_says_that_somebody_is_there(monkeypatch, error, taken):
    class Kernel32(fake_dll.FakeDll):
        last_error = error

        def do_CreateMutexW(self, security, owner, name):
            assert name == single_instance.MUTEX and name.startswith("Local\\") and "EduBotics_GUI_SingleInstance" not in name
            return 0x44
    Kernel32().install(monkeypatch)
    monkeypatch.setattr(single_instance.sys, "platform", "win32")
    assert single_instance.Mutex().taken is taken


# ── what the window says ─────────────────────────────────────────────────────────────────────────────────────

def test_every_panel_the_machine_can_show_has_its_words():
    """The names are read out of its code, and each has a line above; the buttons too."""
    tree = ast.parse(Path(m.__file__).read_text("utf-8"))
    names = {node.args[0].value for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == "Screen"
             and isinstance(node.args[0], ast.Constant)} - {""}
    names |= {each.value for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == "Screen"
              for each in ast.walk(node.args[0]) if isinstance(each, ast.Constant)} - {""}
    from_the_window = {name for name in texts_de.PANELS_DE if name.startswith("webview2") or name == "unlocked"}
    assert set(texts_de.PANELS_DE) == names | from_the_window and len(names) > 12
    assert set(texts_de.BUTTONS_DE) == {m.RETRY, m.NEW_PORT, m.STAY, m.RELOAD, m.CLOSE}
    assert all(above for above, _ in texts_de.PANELS_DE.values())


def js_text(source: str, name: str) -> str:
    """The sentence ``name: 'a' + 'b'`` of a component."""
    found = re.search(name + r"[:=]\s*((?:\s*(?:\+\s*)?'[^']*')+)", source)
    return "".join(re.findall(r"'([^']*)'", found.group(1)))


def test_the_window_says_of_the_same_moment_what_the_page_says():
    source = (REACT / "components" / "StationCloseGuard.jsx").read_text("utf-8")
    assert (js_text(source, "title"), js_text(source, "closing")) == texts_de.PANELS_DE["closing"]
    between = " Steht er unter Strom, können sich seine Motoren jederzeit abschalten, dann fällt er."
    assert js_text(source, "running").replace(between, "") == texts_de.PANELS_DE["close question"][1], "that stands in the line below ours"
    assert js_text(source, "anyway") == texts_de.BUTTONS_DE[m.CLOSE]


def test_the_port_panel_is_the_spec_s_word_for_word():
    spec = (REPO / "docs/specs/2026-11-20-native-app-firmware/SPEC-C-appendix-system-api.md").read_text("utf-8")
    first = texts_de.PANELS_DE["port taken"][1].partition(" Mit einem")[0]
    assert first.partition(" {} ")[2] in re.sub(r"\s+", " ", spec)


@pytest.mark.parametrize("answers, says", [([0], single_instance.HANGS), ([0, 0, single_instance.SHOWN], single_instance.SHOWN),
                                           ([single_instance.CLOSING], single_instance.CLOSING)])
def test_who_has_the_name_is_asked_of_the_lock_and_of_a_window_that_comes_late(tmp_path, monkeypatch, answers, says):
    """A slow first start of a day and an impatient second click: the first one's window comes while the second looks at the lock."""
    monkeypatch.setattr(single_instance, "show_the_other", lambda within_s: answers.pop(0) if len(answers) > 1 else answers[0])
    first, second = (single_instance.HostLock(tmp_path / "host.lock") for _ in range(2))
    assert first.take()
    begun = time.monotonic()
    assert single_instance.who_has_the_name(second, 0.5 if says == single_instance.HANGS else 30.0) == says
    assert says != single_instance.HANGS or time.monotonic() - begun > 0.3, "it was looked for"
    first.over()
    answers[:] = [0]
    assert single_instance.who_has_the_name(second, 30.0) == 0 and not first.take(), "it is the app now"
    second.over()


def test_no_panel_says_anything_of_the_robot_itself():
    """What one says can be read an hour later, when it is not so any more: the line below it is the machine's (``Machine.robot``)."""
    says = {name for name, texts in texts_de.PANELS_DE.items() if re.search(r"\b(Arm|Roboter\w*|Motoren|Strom)\b", " ".join(texts))}
    assert says == {"close question"}, "what the student is about to do to it"


def test_the_words_of_the_arm_are_the_page_s():
    """Of a station that is silent the page knows as much as the window of one that is made to end."""
    copy = (REACT / "components" / "ArmFalls" / "armFallsCopy.js").read_text("utf-8")
    said = re.search(r"STATION_SILENT_ARM_DE =\s+'EduBotics antwortet nicht mehr\. ([^']+)'", copy)[1]
    assert texts_de.ROBOT_DE["ends"] == said and texts_de.ROBOT_DE["nothing"] == ""


def test_whoever_can_halt_the_robot_reads_how():
    """„Stoppen“ went with the page. One that may move of itself is not to be held."""
    assert texts_de.ROBOT_DE["runs"].endswith("hältst du ihn an, indem du dieses Fenster schließt.")
    assert not any("alte ihn fest" in texts_de.ROBOT_DE[each] for each in ("runs", "ends"))
