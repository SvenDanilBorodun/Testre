# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The app's self-test and the look at Smart App Control (spec C, C7-01), with stand-ins for what they start. The real ones run on the
installed app (``test_installed_app.py``)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import textwrap

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "host"), str(REPO / "native" / "engine")]
from edubotics_host import app_window, host, machine, selftest, smart_app_control, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
X, STAY = (app_window.WM_CLOSE, 0), (app_window.WM_COMMAND, app_window.BUTTON_IDS[machine.STAY])
NOBODY_HEARS = ["the page does not take the X", "page -> close question"]


@pytest.fixture
def child(monkeypatch):
    """What a child of the self-test says is what the test's few lines say."""
    from edubotics_proc import spawn

    def says(code: str) -> None:
        code = "import json, sys\ndef say(**fact): print(json.dumps(fact), flush=True)\n" + textwrap.dedent(code)
        monkeypatch.setattr(selftest, "_child_of", lambda name: spawn.python_argv("-c", code))
    return says


def test_a_part_that_works_says_nothing(child):
    child("say(at='site/a.pyd')\nprint('a library that writes')\nprint('[1]')")
    assert selftest.files("engine") == selftest.Part("engine")


@pytest.mark.parametrize("error, sentence", [
    (1260, texts_de.POLICY_BLOCK_DE), (4551, texts_de.POLICY_BLOCK_DE),
    (126, texts_de.INSTALL_DAMAGED_DE.format("site/torch/_C.pyd")), (193, texts_de.INSTALL_DAMAGED_DE.format("site/torch/_C.pyd"))])
def test_a_file_windows_refuses_is_named_and_a_policy_is_told_from_damage(child, error, sentence):
    child(f"say(at='site/torch/_C.pyd')\nsay(refused='site/torch/_C.pyd', error={error})\nsay(at='site/z.pyd')")
    part = selftest.files("engine")
    assert (part.says, part.fails, part.details) == (sentence, True, (f"Windows does not load site/torch/_C.pyd: error {error}",))


def test_a_library_that_ends_the_process_has_its_name_said(child):
    child("say(at='site/a.pyd')\nsay(at='site/av/_core.pyd')\nimport os\nos._exit(5)")
    part = selftest.files("engine")
    assert part.fails and part.says == texts_de.INSTALL_DAMAGED_DE.format("site/av/_core.pyd") and part.details == ("site/av/_core.pyd: exit code 0x5",)


def test_a_step_without_a_file_is_called_by_its_part(child):
    child("sys.exit(1)")
    assert selftest.files("engine").says == texts_de.INSTALL_DAMAGED_DE.format("Roboter, Aufnahme und Modelle")
    child("say(at=\"the robot's node\")\nsys.exit(1)")
    part = selftest.files("engine")
    assert part.says == texts_de.INSTALL_DAMAGED_DE.format("Roboter, Aufnahme und Modelle") and "the robot's node" in part.details[0]


def test_an_error_of_the_use_is_said_without_a_name_of_anybody(child):
    child(r"say(at='a film, written and read')" "\n" r"""sys.exit("OSError: 'C:\\Users\\Jörg Müller\\x.mp4' is broken")""")
    part = selftest.files("capture")
    assert part.fails and "Jörg" not in str(part) and "broken" in part.details[1]


def test_a_child_that_hangs_is_ended(child, monkeypatch):
    monkeypatch.setattr(selftest, "FILES_S", 1.0)
    child("say(at='site/slow.pyd')\nimport time\ntime.sleep(600)")
    part = selftest.files("engine")
    assert part.fails and part.details[0] == "site/slow.pyd: no end within its time"


def test_a_module_that_loads_and_cannot_be_imported_is_a_note_and_no_fault(child):
    child("say(at='site/torchvision/_C.pyd')\nsay(no_module='site/torchvision/_C.pyd', why='ImportError: no PyInit')")
    part = selftest.files("engine")
    assert (part.says, part.fails) == ("", False) and "ImportError: no PyInit" in part.details[0]


def test_a_pc_without_media_foundation_gets_its_sentence_and_the_app(child):
    child("say(at='OpenCV')\nsay(says='Windows fehlt das Media Feature Pack.', code='media_feature_pack')")
    assert selftest.files("capture") == selftest.Part("capture", "Windows fehlt das Media Feature Pack.")


# ── the window ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def app(monkeypatch, tmp_path):
    """The host's log and what it ends with: ``before``, and after each thing the self-test does to its window the next of ``answers``. ``did``
    gets what that was."""
    from edubotics_proc import spawn

    did: list = []
    start = spawn.spawn_child
    waits = tmp_path / "waits"
    waits.mkdir()

    def writes(before: list, *answers: list, code: int = 0) -> list:
        script = f"""
import pathlib, sys, time
said = lambda line: print('12:00:00 [host] ' + ('' if line.startswith(('the page', 'the station')) else 'the window: ') + line, file=sys.stderr, flush=True)
for line in {before!r}: said(line)
for number, answer in enumerate({answers!r}, 1):
    end = time.monotonic() + 30
    while not pathlib.Path({str(waits)!r}, str(number)).exists() and time.monotonic() < end: time.sleep(0.01)
    for line in answer: said(line)
sys.exit({code})"""
        # As the app is started, flags and all: without „-X utf8“ a window on a German Windows writes its umlauts in the PC's own code page.
        monkeypatch.setattr(spawn, "spawn_child", lambda argv, **how: start([*argv[:argv.index("-m")], "-c", script], **how))
        return did

    def tell(pid: int, message: int, button: int = 0) -> None:
        did.append((message, button))
        (waits / str(len(did))).touch()
    monkeypatch.setattr(selftest, "tell_window_of", tell)
    monkeypatch.setattr(selftest, "BETWEEN_S", 0.01)
    return writes


def test_a_window_that_opens_and_whose_page_takes_the_x_is_in_order(app):
    did = app(["starting -> late", "late -> page"], [selftest.TAKEN, "page -> closing soon"])
    part = selftest.window()
    assert (part.says, part.fails, did) == ("", False, [X]) and part.details[0].startswith("the page after 0.")


def test_a_page_whose_script_does_not_run_yet_is_asked_again(app):
    """Run 52179036524: the page was there, its script not yet, and the window asked by itself."""
    did = app(["starting -> page"], NOBODY_HEARS, ["close question -> page"], NOBODY_HEARS, ["close question -> page"], [selftest.TAKEN, "page -> closing"])
    part = selftest.window()
    assert (part.says, part.fails, did) == ("", False, [X, STAY, X, STAY, X])


def test_a_white_page_is_seen(app, monkeypatch):
    """It is „shown“ as well, and only a page whose script runs takes the X."""
    monkeypatch.setattr(selftest, "ANSWERS_S", 0.0)
    did = app(["starting -> page"], NOBODY_HEARS)
    part = selftest.window()
    assert part.fails and part.says == texts_de.NOT_STARTED_DE and "took the X: False" in part.details[0] and did == [X]


def test_a_window_that_closes_over_a_white_page_is_not_in_order(app):
    app(["starting -> page"], ["the page does not take the X", "page -> closing soon"])
    assert selftest.window().fails


@pytest.mark.parametrize("before, after, code, says", [
    (["starting -> webview2 missing"], [], 0, ". ".join(texts_de.PANELS_DE["webview2 missing"]).replace(
        " und danach hier auf „Erneut versuchen“ klicken. Wer", ". Wer")),
    (["starting -> crashed"], [], 0, ". ".join(texts_de.PANELS_DE["crashed"])),
    (["starting -> page"], ["page -> page keeps breaking"], 0, ". ".join(texts_de.PANELS_DE["page keeps breaking"])),
    (["starting -> page"], ["page -> closing"], 1, texts_de.NOT_STARTED_DE),
    ([], [], 1, texts_de.NOT_STARTED_DE)])
def test_every_other_end_of_the_window_is_said_in_its_own_words(app, before, after, code, says):
    app(before, *([after] if after else ()), code=code)
    part = selftest.window()
    assert part.fails and part.says == says


def test_what_the_station_says_of_this_pc_is_said_and_names_nobody(app, monkeypatch):
    monkeypatch.setenv("USERNAME", "Jörg Müller")
    app([selftest.SAID + "Traceback", selftest.SAID + r"EduBotics kann nicht starten: Der Ordner D:\Schule\Jörg Müller ist belegt.", "starting -> sentence"])
    part = selftest.window()
    assert part.fails and part.says == r"EduBotics kann nicht starten: Der Ordner D:\Schule\%USERNAME% ist belegt."
    monkeypatch.setenv("USERNAME", "IT")
    assert selftest._without_the_name(r"Den Ordner D:\pc-IT dürfen auch andere lesen. Bitte die IT bitten.") == (
        r"Den Ordner D:\pc-%USERNAME% dürfen auch andere lesen. Bitte die IT bitten.")
    log = (REPO / "native/host/edubotics_host/host.py").read_text("utf-8")
    assert f'self.log(f"{selftest.SAID}{{line}}")' in log, "what the self-test reads is what the host writes"


def test_nobody_is_sent_to_a_button_that_is_not_there():
    """The installer's last page told a teacher to click „Erneut versuchen“ (trial 10)."""
    for panel in texts_de.PANELS_DE:
        said = selftest._words_of(panel)
        assert said and not any(button in said for button in texts_de.BUTTONS_DE.values()), panel
    assert "Evergreen Bootstrapper“ herunterladen und öffnen. Wer" in selftest._words_of("webview2 missing")
    for phrase, _ in texts_de.WITHOUT_BUTTONS_DE:
        assert any(phrase in below for _, below in texts_de.PANELS_DE.values()), f"no panel says {phrase!r} any more"


def test_the_screens_are_the_machines():
    source = (REPO / "native/host/edubotics_host/machine.py").read_text("utf-8")
    assert machine.PAGE in selftest.LEAVING
    for name in (*selftest.WAITING, *selftest.LEAVING, selftest.ASKS):
        assert f'"{name}"' in source, name
    assert set(selftest.WAITING) <= set(texts_de.PANELS_DE) and selftest.BETWEEN_S > host.DEAF_S
    log = (REPO / "native/host/edubotics_host/host.py").read_text("utf-8")
    assert 'self.log(f"the window: {before.name} -> {self._machine.screen.name}")' in log, "what the self-test reads is what the host writes"
    assert f'self.log("{selftest.TAKEN}" if taken is True' in log


# ── all of it ────────────────────────────────────────────────────────────────────────────────────────────────

class Lock:
    def __init__(self, free: bool) -> None:
        self.free, self.did = free, []

    def take(self) -> bool:
        self.did.append("take")
        return self.free

    def over(self) -> None:
        self.did.append("over")


@pytest.fixture
def steps(monkeypatch):
    did: list = []
    for name in ("station", "window", "programs"):
        monkeypatch.setattr(selftest, name, lambda name=name: did.append((name, selftest.os.environ["LOCALAPPDATA"])) or selftest.Part(name))
    monkeypatch.setattr(selftest, "files", lambda name: did.append((name, "")) or selftest.Part(name))
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: (None, True))
    monkeypatch.setenv("LOCALAPPDATA", "the account's own")
    return did


def test_with_a_desktop_all_is_tried_in_a_folder_that_is_gone_afterwards(steps):
    parts = selftest.run(True)
    assert [name for name, _ in steps] == ["engine", "capture", "window", "programs"] and not any(part.says for part in parts)
    folders = {folder for _, folder in steps[2:]}
    assert len(folders) == 1 and "the account's own" not in folders and not Path(folders.pop()).exists()
    assert selftest.os.environ["LOCALAPPDATA"] == "the account's own"


def test_without_a_desktop_the_station_is_tried_and_the_rest_is_said_to_be_left_out(steps):
    parts = selftest.run(False)
    assert [name for name, _ in steps] == ["engine", "capture", "station"]
    assert [part.says for part in parts[3:]] == [texts_de.NO_DESKTOP_DE] * 2 and not any(part.fails for part in parts)


def test_a_lesson_that_runs_under_this_account_is_not_disturbed(steps, monkeypatch):
    """A second broker empties the one folder of the account, and a second window brings the first one to the front."""
    lock = Lock(False)
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: (lock, True))
    parts = selftest.run(True)
    assert [name for name, _ in steps] == ["engine", "capture", "station"] and lock.did == ["take"]
    assert [part.says for part in parts[3:]] == [texts_de.APP_RUNS_DE] * 2
    free = Lock(True)
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: (free, True))
    selftest.run(True)
    assert free.did == ["take", "over"], "held while it tries, and given back"


def test_where_the_it_has_named_the_folder_the_window_gets_its_lock(steps, monkeypatch):
    """The real folder is used then, and its lock with it: held here, the window found itself „in another session“ (the check of 2026-12-28)."""
    lock = Lock(True)
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: (lock, False))
    monkeypatch.setattr(selftest, "window", lambda: lock.did.append("window") or selftest.Part("window"))
    selftest.run(True)
    assert lock.did == ["take", "over", "window"]
    busy = Lock(False)
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: (busy, False))
    del steps[:]
    parts = selftest.run(True)
    assert [name for name, _ in steps] == ["engine", "capture"] and busy.did == ["take"], "no second station in the folder of a lesson"
    assert [part.says for part in parts[2:]] == [texts_de.APP_RUNS_DE] * 3


def test_whose_folder_is_moved_and_whose_is_not(tmp_path, monkeypatch):
    from edubotics_station import policy

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    for root, moved in ((tmp_path / "Local" / "EduBoticsStation", True), (tmp_path / "eb-daten" / "anna", False), (tmp_path / "Local" / "anna", False)):
        monkeypatch.setattr(policy, "read", lambda *_, root=root, **__: policy.Policy(True, False, "managed", root, root, root))
        assert selftest.lock_of_the_app() == (None, moved)
        (root / "run").mkdir(parents=True)
        (root / "run" / "host.lock").touch()
        lock, is_moved = selftest.lock_of_the_app()
        assert is_moved is moved and lock.take()
        lock.over()


def test_an_app_of_another_account_in_this_windows_session_is_not_brought_to_the_front(steps, monkeypatch):
    """The IT's password, typed in while a pupil's lesson runs: another account's lock is free, and the window's name is taken."""
    from edubotics_host import single_instance

    monkeypatch.setattr(single_instance, "somebody_has_the_name", lambda: True)
    assert [part.says for part in selftest.run(True)[3:]] == [texts_de.APP_RUNS_DE] * 2 and [name for name, _ in steps][2:] == ["station"]


def test_nobody_can_ask_for_the_lock_and_it_goes_on(steps, monkeypatch):
    monkeypatch.setattr(selftest, "lock_of_the_app", lambda: 1 / 0)
    assert [part.name for part in selftest.run(True)] == ["engine", "capture", "window", "programs"]


def test_a_file_that_is_missing_ends_it_before_anything_is_started(steps, monkeypatch):
    monkeypatch.setattr(selftest, "files", lambda name: selftest.Part(name, "kaputt", name == "capture"))
    assert [part.name for part in selftest.run(True)] == ["engine", "capture"] and steps == []


def test_what_is_printed_can_be_sent_on_and_ends_with_its_verdict():
    parts = [selftest.Part("engine"), selftest.Part("programs", "Java-Programme starten nicht.", False, ("broken",))]
    lines = selftest.report(parts, "4.0.0", 41.4).splitlines()
    assert lines == ["Roboter, Aufnahme und Modelle: in Ordnung", "Python- und Java-Programme: Java-Programme starten nicht.", "[TECHNIK] programs: broken",
                     "[TECHNIK] EduBotics 4.0.0, 41 s", "EduBotics 4.0.0 funktioniert auf diesem PC."]
    bad = selftest.report([*parts, selftest.Part("window", "Das Fenster fehlt.", True)], "4.0.0", 1)
    assert bad.splitlines()[-1] == "Das Fenster fehlt."


@pytest.mark.parametrize("text", [r"FileNotFoundError: C:\Users\Jörg Müller\AppData\x", "at D:/schule/jörg/y.py", r"\\\\?\\C:\\Users\\Jörg Müller"])
def test_no_folder_of_a_person_is_in_a_detail(text):
    said = selftest._without_folders(text)
    assert not any(name in said for name in ("Jörg", "jörg", "Müller", "Users")), said


# ── Smart App Control ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("state, build, forbids", [
    (1, {"signed": False}, True), (2, {"signed": False}, True), (0, {"signed": False}, False), (None, {"signed": False}, False),
    ("1", {"signed": False}, False), (1, {"signed": True}, False), (1, None, False)])
def test_only_a_proven_state_holds_an_unsigned_build_back(tmp_path, monkeypatch, state, build, forbids):
    monkeypatch.setattr(smart_app_control, "state", lambda: state)
    if build is not None:
        (tmp_path / "build.json").write_text(json.dumps(build), encoding="utf-8")
    assert smart_app_control.forbids(tmp_path) is forbids


# ── the pupils' programs ─────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sandbox_says(monkeypatch):
    """A stand-in for ``edubotics_sandbox/self_test.py``, and what it was asked."""
    from edubotics_proc import spawn

    asked, python_argv = [], spawn.python_argv

    def says(code: str) -> list:
        monkeypatch.setattr(spawn, "python_argv", lambda *given: asked.append(given) or python_argv("-c", textwrap.dedent(code)))
        return asked
    return says


@pytest.mark.parametrize("message", ["", "Java-Programme starten auf diesem PC nicht."])
def test_the_sandbox_is_asked_on_its_own_folder_and_its_word_is_the_parts(sandbox_says, message):
    detail = "java: not started ([WinError 5] 'C:\\\\Users\\\\Anna\\\\x')" if message else ""
    asked = sandbox_says(f"import json\nprint(json.dumps({{'message': {message!r}, 'detail': {detail!r}}}))")
    part = selftest.programs()
    assert (part.name, part.says, part.fails) == ("programs", message, False), "programs that cannot run on a PC fail nothing"
    assert part.details == (("java: not started ([WinError 5] '…')",) if message else ()), "and no folder of a person's is named"
    assert asked == [("-m", "edubotics_sandbox.self_test", "--runtime", str(selftest.HOME / "sandbox"))]


@pytest.mark.parametrize("code, says", [("import sys\nprint('it broke', file=sys.stderr)\nsys.exit(3)", "it broke"),
                                        ("import sys, time\nprint('it hangs', file=sys.stderr, flush=True)\ntime.sleep(600)", "it hangs")])
def test_a_sandbox_that_says_nothing_is_ended_and_said_to_be_silent(sandbox_says, monkeypatch, code, says):
    monkeypatch.setattr(selftest, "PROGRAMS_S", 3.0)
    sandbox_says(code)
    assert selftest.programs() == selftest.Part("programs", texts_de.PROGRAMS_SILENT_DE, False, (says,))
