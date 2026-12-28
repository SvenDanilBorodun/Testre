# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What can be read of the installer, the launcher and the build without Windows (spec C, C7-01). What they do is tried on GitHub's:
``test_installer.py``, ``test_installer_machine.py``, ``test_installed_app.py``."""

from __future__ import annotations

import ast
import fnmatch
import json
from pathlib import Path
import re
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGING = REPO / "native" / "packaging"
sys.path[:0] = [str(PACKAGING), str(REPO / "native" / "host"), str(REPO / "native" / "engine"), str(REPO / "native" / "protocol")]
import fetch_firmware  # noqa: E402
import handed_on  # noqa: E402
import reference_paths  # noqa: E402
import release_gate  # noqa: E402
from edubotics_host import smart_app_control, texts_de  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import policy  # noqa: E402

pytestmark = pytest.mark.depsfree
OURS = (PACKAGING / "installer" / "native_setup.iss").read_text("utf-8-sig")
THEIRS = Path(reference_paths.abspath(reference_paths.WSL_INSTALLER)).read_text("utf-8-sig")
LAUNCHER = (PACKAGING / "launcher" / "launcher.c").read_text("utf-8")
WORKFLOW = (REPO / ".github" / "workflows" / "native-build.yml").read_text("utf-8")


def code_of(text: str) -> str:
    """An Inno script without its comments."""
    return "\n".join(line for line in re.sub(r"\{ [^}]*\}", "", text).splitlines() if not line.lstrip().startswith(";"))


def setting(text: str, name: str) -> list:
    return re.findall(rf"(?m)^{name}=(.*)$", code_of(text))


# ── the two products on one PC ───────────────────────────────────────────────────────────────────────────────

def test_the_native_installer_shares_no_id_and_no_path_with_the_wsl_product():
    guid = r"\{[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}\}"
    theirs, ours = re.findall(guid, THEIRS), re.findall(guid, OURS)
    assert len(set(theirs)) == len(set(ours)) == 1 and set(theirs).isdisjoint(ours), "its AppId is what the notice about the old product looks for"
    assert setting(OURS, "DefaultDirName") == [r"{autopf}\EduBotics Station"] and setting(THEIRS, "DefaultDirName") == [r"{autopf}\EduBotics"]
    assert setting(OURS, "AppName") == ["{#APP_NAME}"] and texts_de.APP_DE != setting(THEIRS, "AppName")[0]
    assert policy.STATION != policy.OTHER_PRODUCT
    for place in re.findall(r"\{(?:localappdata|autopf|commonappdata|commonpf|userpf)\}\\([^'\";\\\n]*)", code_of(OURS)):
        assert place in ("EduBotics Station", "{#DATA_FOLDER}"), place


def test_what_it_deletes_is_its_own():
    deletes = re.findall(r"(?:DelTree|DeleteFile|RemoveDir)\((.*?)[,)]", code_of(OURS)) + re.findall(r'(?m)^Type: \w+; Name: "(.*?)"', code_of(OURS))
    assert len(deletes) >= 10
    for what in deletes:
        assert "{app}" in what or what in ("KitRoot", "Folder", "Aside"), what
    assert re.findall(r"Ask\('\{#(\w+)\}', (.*?)\);", OURS) == [("DELETE_DATA_DE", "Own"), ("DELETE_KIT_DE", "KitRoot")]
    assert r"Own := ExpandConstant('{localappdata}\{#DATA_FOLDER}');" in OURS
    assert "if UninstallSilent or not DirExists(Folder) then\n    exit;\n  if MsgBox(Question + #13#10#13#10 + Folder, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES" in OURS, (
        "without an answer nothing of a pupil's goes")
    assert "Kalibrierung aller Benutzerkonten dieses PCs wird gelöscht." in texts_de.INSTALLER_DE["delete kit"]


def test_what_it_asks_at_the_end_is_asked_at_the_end():
    """Inno Setup judges the ``Check:`` of an uninstall entry while it INSTALLS (seen on windows-2025, run 52178832969): the question came at
    every installation, and an old „Ja“ deleted without a word years later. So there is no such entry, and only the uninstaller's own code asks."""
    code = code_of(OURS)
    assert "[UninstallRun]" not in code
    section = code[code.index("[UninstallDelete]"):code.index("[Code]")]
    assert "Check:" not in section and all('Name: "{app}' in line for line in section.splitlines() if line.startswith("Type:"))
    body = code[code.index("procedure CurUninstallStepChanged"):]
    assert code.count("Ask('") == body.count("Ask('") == 2 and "if (CurUninstallStep <> usPostUninstall) or UninstallSilent then\n    exit;" in body, "the program is gone before a pupil's work is"


# ── the installer ────────────────────────────────────────────────────────────────────────────────────────────

def test_it_installs_for_64_bits_and_closes_nobodys_app():
    for name in ("ArchitecturesAllowed", "ArchitecturesInstallIn64BitMode"):
        assert setting(OURS, name) == ["x64compatible"]
    assert setting(OURS, "CloseApplications") == setting(OURS, "RestartApplications") == ["no"]
    assert setting(OURS, "PrivilegesRequired") == ["admin", "lowest"]


def test_the_one_for_a_pc_tells_the_it_who_updates_it_and_takes_only_that_back():
    line = next(line for line in OURS.splitlines() if line.startswith("Root: HKLM"))
    assert '"UpdateMode"; ValueData: "managed"' in line and "{#POLICY_KEY}" in line
    assert line.endswith("Flags: uninsdeletevalue uninsdeletekeyifempty"), "DataRoot and the rest of the key are the IT's"
    assert OURS.count("HKLM; Subkey") == 1 and re.search(r"#ifdef Machine\n\[Registry\]", OURS)


def test_the_access_lists_have_one_home():
    assert not re.search(r"icacls|D:P|O:BA|Permissions:", code_of(OURS))
    assert all(sddl not in OURS for sddl in (kit_calib.KIT_ROOT_SDDL, kit_calib.KIT_CALIB_SDDL, kit_calib.KIT_FILE_SDDL))
    assert "edubotics_proc.kit_calib --apply-installer-acl" in OURS and "edubotics_sandbox.win_acl --grant-runtime" in OURS


def test_both_installers_let_the_container_into_its_folder_and_the_app_is_installed_without_it_too():
    """Nobody else does, and no start looks for it: a pupil's first program has to find it there. Where it fails Python and Java do not run,
    which the self-test says next, and the app works."""
    body = OURS[OURS.index("function MakeItTheOne"):OURS.index("procedure CurStepChanged")]
    for_everybody = re.sub(r"(?s)#ifdef Machine\n.*?#endif\n", "", body)
    [grant] = [line.strip() for line in for_everybody.splitlines() if "--grant-runtime" in line]
    assert grant.startswith("RunNew('edubotics_sandbox.win_acl --grant-runtime \"'") and "\\sandbox\"', Reason);" in grant, grant


def test_the_pointer_moves_after_the_self_test_and_nothing_else_moves_it():
    body = OURS[OURS.index("function MakeItTheOne"):OURS.index("procedure CurStepChanged")]
    order = [body.index(step) for step in ("--apply-installer-acl", "--grant-runtime", "edubotics_host.selftest", "ReplaceLauncher", "WriteCurrent(NewFolder)", "DeleteVersions(")]
    assert order == sorted(order)
    assert OURS.count("WriteCurrent(") == 2 and OURS.count("current.txt'));") == 1 and "REPLACE_AND_WAIT = $9;" in OURS
    assert "FlushFileBuffers(Target)" in OURS, "after a power cut an empty line is no version"


def test_it_asks_nobody_beyond_the_pc():
    assert not re.search(r"https?:|Download|bootstrapper|WebView2", code_of(OURS))


def test_the_look_at_smart_app_control_is_in_an_unsigned_one_alone():
    guarded = re.findall(r"(?s)#ifndef Signed\n(.*?)#endif", OURS)
    assert len(guarded) == 2 and all("SmartAppControlMayStopIt" in part for part in guarded)
    outside = re.sub(r"(?s)#ifndef Signed\n.*?#endif", "", OURS)
    assert "SmartAppControl" not in outside and "SAC_BLOCKS" not in outside
    assert smart_app_control.KEY in guarded[0] and smart_app_control.NAME in guarded[0]
    assert "(State = 1) or (State = 2)" in guarded[0] and (smart_app_control.ON, smart_app_control.EVALUATION) == (1, 2)


# ── names and words ──────────────────────────────────────────────────────────────────────────────────────────

GIVEN = handed_on.definitions("4.0.0")


def test_every_name_the_installer_and_the_launcher_use_is_handed_to_them():
    own = set(re.findall(r"(?m)^#define (\w+)", OURS)) | {"App", "Launcher", "Output", "NeedsMB"}
    used = set(re.findall(r"\{#(\w+)\}", OURS))
    assert used - own <= set(GIVEN), used - own - set(GIVEN)
    words = set(re.findall(r"\b(?:[A-Z]+_)+DE\b|\bAPP_(?:NAME|ID)\b", re.sub(r"(?s)/\*.*?\*/", "", LAUNCHER)))
    assert words <= set(GIVEN) and {"VANISHED_DE", "APP_GONE_DE", "POLICY_BLOCK_DE", "CHECK_BEGINS_DE", "APP_ID"} <= words
    unused = {name for name in GIVEN if name not in used | words and name not in (PACKAGING / "launcher/launcher.rc").read_text("utf-8")}
    assert unused == set(), "handed on to nobody"


def test_the_name_of_the_app_has_one_home():
    """It can still change before the first release."""
    for path in [*(PACKAGING / "launcher").iterdir(), *(PACKAGING / "installer").iterdir(), *PACKAGING.glob("*.ps1"), *PACKAGING.glob("*.py")]:
        assert texts_de.APP_DE not in path.read_text("utf-8-sig"), path


@pytest.mark.parametrize("text", ['a "quote"', "an apostrophe's", "two\nlines", "100 %", "{app}"])
def test_a_sentence_one_of_the_two_languages_would_read_as_its_own_is_refused(text):
    with pytest.raises(ValueError):
        handed_on.for_inno({"X": text})


def test_the_launcher_goes_by_the_host_s_own_codes():
    host = (REPO / "native/host/edubotics_host/__main__.py").read_text("utf-8")
    number = int(re.search(r"(?m)^EXIT_NO_WINDOW = (\d+)", host)[1])
    assert f"#define EXIT_NO_WINDOW {number} " in LAUNCHER.replace("\n", " \n") and "code == EXIT_SAID || code == EXIT_NO_WINDOW" in LAUNCHER
    assert 'L"edubotics_host"' in LAUNCHER and "-X utf8 -I -m" in LAUNCHER


# ── the firmware ─────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, means", [("none\n", None), ("7\n", 7), ("120", 120)])
def test_the_pin_is_none_or_a_number(tmp_path, monkeypatch, text, means):
    monkeypatch.setattr(fetch_firmware, "PIN", tmp_path / "firmware.pin")
    fetch_firmware.PIN.write_text(text)
    assert fetch_firmware.pinned() == means


@pytest.mark.parametrize("text", ["", " \n", "0", "07", "-1", "7 8", "None", "https://example.org/fw.bin", "native/firmware/x.bin", "ab" * 32])
def test_anything_else_in_the_pin_stops_the_build(tmp_path, monkeypatch, text):
    monkeypatch.setattr(fetch_firmware, "PIN", tmp_path / "firmware.pin")
    fetch_firmware.PIN.write_text(text)
    with pytest.raises(fetch_firmware.Refused, match="none or the number of a build"):
        fetch_firmware.pinned()


def test_the_committed_pin_and_allowlist_agree():
    assert fetch_firmware.main(["--allowlist", "--check"]) == 0


def test_whether_a_file_is_the_firmware_is_for_fwcheck_alone_to_say():
    tree = ast.parse((PACKAGING / "fetch_firmware.py").read_text("utf-8"))
    imported = {name.split(".")[0] for node in ast.walk(tree) for name in (
        [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])}
    assert not imported & {"hashlib", "cryptography", "hmac", "ecdsa"} and "edubotics_boardproto" in imported
    build = (PACKAGING / "build.ps1").read_text("utf-8-sig")
    assert build.count("Get-FileHash") == 1 and "$setup.FullName).Hash" in build, "the installers' own hashes, and no other"


def test_no_key_and_nothing_that_signs_firmware_is_near_the_build():
    for path in [path for folder in (PACKAGING, REPO / ".github") for path in folder.rglob("*") if path.is_file()]:
        text = path.read_text("utf-8", "replace")
        assert not re.search("BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY", text), path
        assert "sign_release.sh --" not in text and "espsecure" not in text, path


# ── what holds a release back ────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def ready(tmp_path, monkeypatch) -> dict:
    """A build with nothing against it; its environment."""
    (tmp_path / "VERSION").write_text("4.0.0\n")
    (tmp_path / "firmware.pin").write_text("7\n")
    monkeypatch.setattr(release_gate, "VERSION_FILE", tmp_path / "VERSION")
    monkeypatch.setattr(fetch_firmware, "PIN", tmp_path / "firmware.pin")
    monkeypatch.setattr(fetch_firmware, "NATIVE", tmp_path / "native")
    monkeypatch.setattr(fetch_firmware, "RELEASES", tmp_path / "native/firmware/releases")
    (tmp_path / "native/firmware/releases/7").mkdir(parents=True)
    (tmp_path / "native/firmware/releases/7/SIGNED-MANIFEST.json").write_text("{}")
    monkeypatch.setattr(release_gate.unmeasured, "entries", lambda: [])
    return {"REACT_APP_CLOUD_API_URL": "https://api.example.org", "REACT_APP_SUPABASE_URL": "https://db.example.org", "REACT_APP_SUPABASE_ANON_KEY": "x" * 40}


def test_a_release_with_nothing_against_it_goes(ready):
    assert release_gate.reasons("v4.0.0", ready) == []


def test_each_reason_holds_it_back(ready, monkeypatch):
    assert len(release_gate.reasons("v4.0.1", ready)) == 1
    assert len(release_gate.reasons("v4.0.0", {**ready, "REACT_APP_SUPABASE_URL": "https://supabase.ci.test"})) == 1
    assert len(release_gate.reasons("v4.0.0", {**ready, "REACT_APP_CLOUD_API_URL": ""})) == 1
    fetch_firmware.PIN.write_text("8\n")
    assert "releases/8/SIGNED-MANIFEST.json is not there" in release_gate.reasons("v4.0.0", ready)[0], "the database would be changed before anybody saw it"
    fetch_firmware.PIN.write_text("none\n")
    assert "firmware.pin is none" in release_gate.reasons("v4.0.0", ready)[0]
    monkeypatch.setattr(release_gate.unmeasured, "entries", lambda: [{"constant": "JOINT_SIGNS"}])
    assert "1 values wait for the bench" in release_gate.reasons("v4.0.0", ready)[0]


def test_today_a_tag_builds_nothing():
    """The bench comes last (D-20261223-native-build-before-bench): as long as a value waits for it, no app reaches a school."""
    waiting = json.loads((REPO / "native/bench/unmeasured.json").read_text("utf-8"))
    assert not waiting or any("wait for the bench" in reason for reason in release_gate.reasons("v0.0.0", {}))
    build = (PACKAGING / "build.ps1").read_text("utf-8-sig")
    assert build.index("release_gate.py') $env:GITHUB_REF") < build.index("'stage_base.ps1')"), "it is asked before anything is built"
    assert "if ($env:GITHUB_REF -like 'refs/tags/*') {" in build


# ── the workflow ─────────────────────────────────────────────────────────────────────────────────────────────

def test_a_change_of_the_installer_is_tried_on_windows_before_it_is_merged():
    """The script has no other run. The filter of the pull request names every file the job of the small app uses, and that job alone runs."""
    paths = re.findall(r'"(.*?)"', re.search(r"(?m)^  pull_request:\n    branches: \[main\]\n(?:    #.*\n)*    paths:\n((?:      - .*\n)+)", WORKFLOW)[1])
    job = WORKFLOW[WORKFLOW.index("\n  installer:\n"):WORKFLOW.index("\n  app:\n")]
    of_the_job = {path.replace("\\", "/") for path in re.findall(r"native[\\/][\w.\\/-]+\.(?:py|ps1|lock)", job)}
    tests = [path for path in of_the_job if "/tests/test_" in path]
    tools = {f"native/tests/tools/{name}.py" for path in (*tests, "native/tests/tools/wizard.py")
             for name in re.findall(r"(?m)^import (\w+)", (REPO / path).read_text("utf-8")) if (REPO / "native" / "tests" / "tools" / f"{name}.py").is_file()}
    scripts = {name for name in re.findall(r'script\("([\w.]+)"', (REPO / "native/tests/tools/small_app.py").read_text("utf-8"))}
    scripts |= set(re.findall(r"\$Packaging '([\w.]+)'", (PACKAGING / "installers.ps1").read_text("utf-8-sig"))) - {"launcher"}
    of_the_script = {f"native/{'engine' if name.startswith('edubotics_proc') else 'sandbox'}/{name.replace('.', '/')}.py"
                     for name in re.findall(r"RunNew\('(\w+\.\w+) ", OURS)}
    used = {".github/workflows/native-build.yml", "native/packaging/installer/native_setup.iss", "native/packaging/launcher/launcher.c", *of_the_job, *tools,
            *(f"native/packaging/{name}" for name in scripts), *of_the_script}
    assert len(tests) == 2 and len(tools) == 4 and len(scripts) == 5 and len(of_the_script) == 2, (tests, tools, scripts, of_the_script)
    assert all((REPO / path).is_file() for path in used)
    assert {path for path in used if not any(fnmatch.fnmatch(path, each) for each in paths)} == set(), "a change of it would go unseen"
    assert {each for each in paths if not any(fnmatch.fnmatch(path, each) for path in used)} == set(), "nothing of the job needs it"
    ends = re.search(r"\n  app:\n(.*?)    steps:", WORKFLOW, re.S)[1]
    assert "    if: github.event_name != 'pull_request'\n" in ends and "github.event_name" not in job, "the real app takes the better part of an hour"


def test_the_build_on_github_reads_and_publishes_nothing_by_itself():
    code = "\n".join(line for line in WORKFLOW.splitlines() if not line.lstrip().startswith("#"))
    assert "secrets." not in code and "vars." not in code and "environment:" not in code and "pull_request_target" not in code
    assert re.findall(r"(?m)^ *(?:contents|packages|id-token|actions): .*$", code) == ["  contents: read"]
    assert re.search(r"(?m)^        default: false$", code) and "if: ${{ inputs.installers }}" in code
    for name in release_gate.OF_THE_PAGE:
        assert release_gate.PLACEHOLDER in re.search(rf"{name}: (.*)", code)[1], "a build made here can be told from a release"
