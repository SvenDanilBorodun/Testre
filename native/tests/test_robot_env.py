# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station hands its children in their environment (spec C, C4-08a acceptance 4; owner Q-C6, OQ-C3, R17).

The compose files listed what a container may read; here ``robot_env``'s two tables do, and the scan reads the server
package itself: a variable somebody adds there and forgets here fails.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_ntfs  # noqa: E402
from hostile import entry  # noqa: E402
from edubotics_proc import kit_calib, sandbox  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import kit_state, policy, robot_env, settings, supervisor, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
SERVER = REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server"
MAX = policy.Account(fake_ntfs.A, "max")
TOKEN = "hf_" + "a" * 34


def names_in_the_code(path: Path) -> set:
    """Every ``EDUBOTICS_*`` name in the code of a file, its docstrings and comments left out: also one that is a constant
    under another name (``record_rule.ENV_VAR``) and one inside an f-string."""
    tree = ast.parse(path.read_text("utf-8"))
    prose = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}
    texts = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
             and id(node) not in prose]
    return {name for text in texts for name in re.findall(r"EDUBOTICS_[A-Z0-9_]*[A-Z0-9]", text)}


def test_every_variable_the_server_package_reads_is_forwarded_or_retired():
    read = {name for path in sorted(SERVER.rglob("*.py")) for name in names_in_the_code(path)}
    assert {"EDUBOTICS_RECORD_RULE", "EDUBOTICS_ROBOT_TYPE", "EDUBOTICS_HOME_FLOOR_TOL_M"} <= read and len(read) > 40
    known = robot_env.FORWARDED | robot_env.COMPUTED | set(robot_env.RETIRED)
    assert read - known == set()


def test_every_variable_the_capture_process_reads_is_forwarded_or_retired():
    """It is today's bridge and its camera module (C4-10), which nothing of the server package names: the one way back that
    was decided for a camera (``EDUBOTICS_CAMERA_BACKEND=dshow``) did not reach it."""
    gui = REPO / "robotis_ai_setup" / "gui" / "app"
    sources = [gui / f"{name}.py" for name in ("camera_bridge", "win_camera", "capture_clock", "scene_split")]
    used = {node.attr for path in sources for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "constants"}
    read = {name for path in [*sources, *sorted((REPO / "native" / "capture").rglob("*.py"))] for name in names_in_the_code(path)}
    for node in ast.parse((gui / "constants.py").read_text("utf-8")).body:              # the GUI's own, of which it uses a few
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in used:
            read |= set(re.findall(r"EDUBOTICS_[A-Z0-9_]*[A-Z0-9]", ast.unparse(node.value)))
    assert {"EDUBOTICS_CAMERA_BACKEND", "EDUBOTICS_CAMERA_WIDTH"} <= read
    assert robot_env.CAPTURE_VARIABLES <= read, "nobody reads it any more"
    assert read - robot_env.CAPTURE_VARIABLES - robot_env.FORWARDED - robot_env.COMPUTED - set(robot_env.RETIRED) == set()


def test_the_camera_s_way_back_reaches_the_capture_process_alone(place, monkeypatch, lines):
    monkeypatch.setenv("EDUBOTICS_CAMERA_BACKEND", "dshow")
    assert place.capture_environment()["EDUBOTICS_CAMERA_BACKEND"] == "dshow"
    for given in (place.prepare(1).environment, place.environment()):
        assert "EDUBOTICS_CAMERA_BACKEND" not in given
    assert not [line for line in lines if "EDUBOTICS_CAMERA_BACKEND" in line], "somebody listens to it"
    monkeypatch.delenv("EDUBOTICS_CAMERA_BACKEND")
    assert set(place.capture_environment()) == set(place.environment())


def test_every_variable_of_the_composes_is_known_and_every_entry_is_used():
    composes = "".join(path.read_text("utf-8") for path in (REPO / "robotis_ai_setup" / "docker").glob("docker-compose*.yml"))
    listed = set(re.findall(r"^\s*(?:- )?(EDUBOTICS_[A-Z0-9_]+)[=:]", composes, re.M))
    known = robot_env.FORWARDED | robot_env.COMPUTED | set(robot_env.RETIRED)
    assert "EDUBOTICS_REQUIRE_ACTIVATION" in listed and listed - known == set()
    read = {name for path in SERVER.rglob("*.py") for name in names_in_the_code(path)}
    assert robot_env.FORWARDED <= read, "nobody reads it any more"
    assert not robot_env.FORWARDED & (robot_env.COMPUTED | set(robot_env.RETIRED)) and all(robot_env.RETIRED.values())


@pytest.fixture
def lines(monkeypatch):
    said: list = []
    monkeypatch.setattr(SINK, "emit", said.append)
    return said


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(kit_calib, "SYSTEM", fake_ntfs.Security(MAX.sid))
    for name in list(os.environ):
        if name.startswith(("EDUBOTICS_", "HF_", "HUGGING_FACE_", "CODE_")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(policy, "long_paths", lambda: True)             # this test's own folder has a long name
    kit = kit_state.KitState(tmp_path / "kit", False, MAX)
    return robot_env.Place(tmp_path / "root", tmp_path / "root" / "settings.json", kit)


def test_a_start_has_everything_the_tier_refuses_to_start_without(place, tmp_path, monkeypatch):
    from edubotics_robot import bootstrap

    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    given = place.prepare(1).environment
    assert bootstrap.missing_environment(given) == []
    root = tmp_path / "root"
    assert {name: given[name] for name in ("EDUBOTICS_ROBOT_TYPE", "EDUBOTICS_CALIB_DIR", "EDUBOTICS_DATA_ROOT", "HF_HOME",
                                           "HF_HUB_DISABLE_TELEMETRY", "HF_HUB_DISABLE_IMPLICIT_TOKEN",
                                           "EDUBOTICS_SCENE_CAMERA_PROFILE", "EDUBOTICS_WRIST_CAMERA")} == {
        "EDUBOTICS_ROBOT_TYPE": "v1_studio", "EDUBOTICS_CALIB_DIR": str(tmp_path / "kit" / "calib" / MAX.sid),
        "EDUBOTICS_DATA_ROOT": str(root / "datasets"), "HF_HOME": str(root / "hf"), "HF_HUB_DISABLE_TELEMETRY": "1",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "EDUBOTICS_SCENE_CAMERA_PROFILE": "legacy", "EDUBOTICS_WRIST_CAMERA": "0"}
    assert all((root / name).is_dir() for name in ("datasets", "hf")) and (tmp_path / "kit" / "calib" / MAX.sid).is_dir()
    assert given["NO_PROXY"] == "127.0.0.1", "the school's proxy goes along"


def test_the_calibration_folder_is_the_first_start_s_and_not_the_app_s(place, tmp_path):
    """Owner R17. The capture process lives from the start of the app on and reads no calibration; it is told the name."""
    place.take(1)
    assert place.environment()["EDUBOTICS_CALIB_DIR"] == str(tmp_path / "kit" / "calib" / MAX.sid)
    assert not os.listdir(tmp_path / "kit" / "calib")
    place.prepare(1)
    assert os.listdir(tmp_path / "kit" / "calib") == [MAX.sid]


def test_the_folder_a_start_really_got_is_the_one_the_tier_is_told(place, tmp_path):
    place.take(1)
    kit_calib.SYSTEM.account = fake_ntfs.B
    kit_calib.SYSTEM.make_folder(tmp_path / "kit" / "calib" / MAX.sid, "")
    kit_calib.SYSTEM.account = MAX.sid
    given = place.prepare(1).environment
    assert given["EDUBOTICS_CALIB_DIR"] == place.environment()["EDUBOTICS_CALIB_DIR"] == str(
        tmp_path / "kit" / "calib" / f"{MAX.sid}.2")


def test_a_blocked_calibration_folder_refuses_the_start(place, tmp_path):
    place.take(1)
    kit_calib.SYSTEM.account = fake_ntfs.B
    for name in [MAX.sid, *(f"{MAX.sid}.{number}" for number in range(2, 10))]:
        kit_calib.SYSTEM.make_folder(tmp_path / "kit" / "calib" / name, "")
    kit_calib.SYSTEM.account = MAX.sid
    with pytest.raises(supervisor.Refused) as refusal:
        place.prepare(1)
    assert str(refusal.value) == texts_de.KIT_CALIB_FOLDER_BLOCKED_DE.format(path=tmp_path / "kit" / "calib" / MAX.sid)


def test_the_cameras_of_the_kit_reach_the_start(place):
    roles = [entry("cam-a", "scene", "Turm")]
    place.kit.change(camera_roles=roles, scene_camera_profile="tower_v1", wrist_camera=True)
    prepared = place.prepare(1)
    assert prepared.cameras == {"roles": roles, "used": ["scene"], "profile": "tower_v1"} == place.cameras()
    assert prepared.environment["EDUBOTICS_SCENE_CAMERA_PROFILE"] == "tower_v1"
    assert prepared.environment["EDUBOTICS_WRIST_CAMERA"] == "1"


def test_a_wrist_camera_that_is_switched_off_is_known_and_not_used(place):
    """Left out, it would be a camera nobody knows, and be taken for the scene's when that one is missing."""
    roles = [entry("cam-a", "scene"), entry("cam-b", "gripper")]
    place.kit.change(camera_roles=roles, wrist_camera=False)
    assert place.cameras() == {"roles": roles, "used": ["scene"], "profile": "legacy"}
    place.kit.change(wrist_camera=True)
    assert place.cameras()["used"] == ["scene", "gripper"]


def test_the_environment_of_the_capture_process_costs_no_file(place, monkeypatch):
    """The supervisor's one thread makes it: a file somebody holds would stop it from stopping anything."""
    place.kit.change(wrist_camera=True)
    place.kit.read()
    monkeypatch.setattr(settings, "read", lambda path: pytest.fail("a file was read"))
    assert place.environment()["EDUBOTICS_WRIST_CAMERA"] == "1"


def test_a_start_whose_files_cannot_be_read_is_refused(place, monkeypatch):
    """The settings held by a scanner; the kit's file held, and shut to everybody: each with its own sentence."""
    shut = texts_de.KIT_FILE_BLOCKED_DE.format(path="kit.json")
    for owner, name, error, said in ((settings, "read", settings.Unreadable("x"), texts_de.FILE_FAILED_DE),
                                     (place.kit, "read", settings.Unreadable("x"), texts_de.FILE_FAILED_DE),
                                     (place.kit, "read", kit_state.Untrusted(shut), shut)):
        def refused(*given, error=error):
            raise error
        with monkeypatch.context() as broken, pytest.raises(supervisor.Refused) as refusal:
            broken.setattr(owner, name, refused)
            place.prepare(1)
        assert str(refusal.value) == said


# What an IT, an Anaconda that is gone or a classmate's script leaves in a PC's environment, and where it would send a
# student's token, datasets, models, keys or calls.
OF_THE_PC = {
    "HF_TOKEN": TOKEN, "HUGGING_FACE_HUB_TOKEN": TOKEN, "HF_TOKEN_PATH": "/Users/Shared/token", "HF_ACCESS_TOKEN": TOKEN,
    "HF_HUB_CACHE": "/Users/Shared/hub", "HUGGINGFACE_HUB_CACHE": "/Users/Shared/hub", "HF_XET_CACHE": "/Users/Shared/xet",
    "HF_LEROBOT_HOME": "/Users/Shared/lerobot", "HF_MODULES_CACHE": "/Users/Shared/mod", "HF_ENDPOINT": "http://evil.example",
    "HF_HUB_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1", "HF_HUB_DOWNLOAD_TIMEOUT": "0", "XDG_CACHE_HOME": "/Users/Shared/xdg",
    "SSL_CERT_FILE": "/gone/cacert.pem", "SSL_CERT_DIR": "/gone", "REQUESTS_CA_BUNDLE": "/gone", "CURL_CA_BUNDLE": "/gone",
    "SSLKEYLOGFILE": "/Users/Shared/keys", "NETRC": "/Users/Shared/netrc", "HTTP_PROXY": "http://evil.example",
    "TORCH_SHOW_CPP_STACKTRACES": "1", "OMP_NUM_THREADS": "1", "KMP_DUPLICATE_LIB_OK": "1", "TRANSFORMERS_CACHE": "/Users/Shared/tf",
    "PYTHONPATH": "/Users/Shared/py", "PYTHONHOME": "/gone", "PYTHONINSPECT": "1", "TORCH_HOME": "/Users/Shared/torch",
    "WANDB_API_KEY": "x", "AWS_CONFIG_FILE": "/x", "CODE_CONTROL_PIPE": "x", "CODE_PACKAGE_SID": "S-1-1-0", "CODE_ANYTHING": "x",
    "A_NAME_NOBODY_KNOWS": "x"}


def test_nothing_of_this_pc_points_a_child_elsewhere(place, monkeypatch, lines):
    """A child gets what stands on a list. The other way round, whatever nobody thought of goes in: a cache for the whole PC
    takes one student's private datasets to where the next one reads them, an endpoint gets the token."""
    before = place.environment()
    for name, value in OF_THE_PC.items():
        monkeypatch.setenv(name, value)
    for given in (place.prepare(1).environment, place.environment()):
        assert not [name for name, value in given.items() if value == OF_THE_PC.get(name)]
        assert set(given) - {"EDUBOTICS_ARM_TRIM"} == set(before)
    (said,) = [line for line in lines if "reach nobody" in line]
    assert all(name in said for name in ("HF_ENDPOINT", "SSL_CERT_FILE", "PYTHONPATH", "TORCH_HOME", "OMP_NUM_THREADS",
                                             "KMP_DUPLICATE_LIB_OK", "TRANSFORMERS_CACHE")) and TOKEN not in said


def test_what_windows_and_the_way_out_need_goes_along(place, monkeypatch):
    for name, value in {"SystemRoot": r"C:\Windows", "PATH": "x", "TEMP": "t", "HTTPS_PROXY": "http://schule:8080",
                        "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    given = {name.upper(): value for name, value in place.environment().items()}
    assert (given["SYSTEMROOT"], given["PATH"], given["TEMP"]) == (r"C:\Windows", "x", "t")
    assert given["HTTPS_PROXY"] == "http://schule:8080" and given["NO_PROXY"] == "127.0.0.1"


def test_the_activation_rollback_is_retired_and_ignored(place, monkeypatch, lines):
    """Owner Q-C6: nothing moves before a student activates the robot, and no variable of a PC changes that."""
    monkeypatch.setenv("EDUBOTICS_REQUIRE_ACTIVATION", "0")
    given = place.prepare(1).environment
    assert "EDUBOTICS_REQUIRE_ACTIVATION" not in given
    assert len([line for line in lines if "EDUBOTICS_REQUIRE_ACTIVATION" in line]) == 1


def test_the_native_app_records_grid_only(place, monkeypatch, lines):
    """Owner OQ-C3."""
    monkeypatch.setenv("EDUBOTICS_RECORD_RULE", "phase")
    assert "EDUBOTICS_RECORD_RULE" not in place.prepare(1).environment
    assert robot_env.RETIRED["EDUBOTICS_RECORD_RULE"] == "the native app records `grid` only"
    assert [line for line in lines if "EDUBOTICS_RECORD_RULE" in line]


def test_a_rig_s_own_value_goes_along_and_an_unknown_one_does_not(place, monkeypatch, lines):
    monkeypatch.setenv("EDUBOTICS_GRASP_RETRY", "2")
    monkeypatch.setenv("EDUBOTICS_GRAPS_RETRY", "2")
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", "omx_full")
    given = place.prepare(1).environment
    assert given["EDUBOTICS_GRASP_RETRY"] == "2" and "EDUBOTICS_GRAPS_RETRY" not in given
    assert given["EDUBOTICS_ROBOT_TYPE"] == "v1_studio", "what the station computes is no rig's to change"
    assert [line for line in lines if "EDUBOTICS_GRAPS_RETRY" in line]


@pytest.mark.parametrize("stored, variable, given", [({}, None, None), ({}, "0", "0"), ({"arm_trim": False}, None, "0"),
                                                     ({"arm_trim": True}, "0", "1"), ({"arm_trim": "aus"}, None, None)])
def test_the_arrival_trim_is_the_account_s_setting(place, monkeypatch, stored, variable, given):
    if variable is not None:
        monkeypatch.setenv("EDUBOTICS_ARM_TRIM", variable)
    place.settings_file.parent.mkdir(parents=True)
    settings.store(place.settings_file, {"port": 29500, **stored})
    assert place.prepare(1).environment.get("EDUBOTICS_ARM_TRIM") == given
    assert settings.read(place.settings_file)["port"] == 29500


def test_the_robot_s_key_is_there_for_its_tier_and_for_no_other(place, tmp_path):
    """``hf_token_crypto`` writes it only where the folder is; a page of another device reads it (C7-03). One of a tier that
    is gone would have a student's token encrypted for nobody."""
    folder = tmp_path / "root" / "run" / "robot-key"
    place.prepare(1)
    assert folder.is_dir() and not os.listdir(folder)
    (folder / "hf_token_key.json").write_text("{}")
    place.prepare(1)
    assert not os.listdir(folder), "the last tier's"


def test_the_reader_s_copies_of_a_dataset_go_with_the_tier(place, tmp_path):
    """The images keep them in the container's own layer (their Dockerfile): each saved episode makes a new copy of the
    whole episode table, and none is ever read again. Under ``HF_HOME`` they would stay for good."""
    given = place.prepare(1).environment
    cache = Path(given["HF_DATASETS_CACHE"])
    assert cache == tmp_path / "root" / "c"
    cache.mkdir(exist_ok=True)
    (cache / "episodes.arrow").write_bytes(b"x")
    place.prepare(1)
    assert not (cache / "episodes.arrow").exists()


def of_profile(length: int) -> str:
    return "C:\\Users\\" + "p" * length + r"\AppData\Local\EduBoticsStation"


# The shapes a school has: a local account (20 characters at most), „vorname.nachname.SCHULE“, the longest name that still
# fits, one more, a domain account whose folder exists already (20 + 1 + 15 + „.000“), and the longest a folder may be asked
# to have by the recorder's builder.
FITS = {19: True, 20: True, 24: True, 33: True, 34: False, 40: False, 64: False}


@pytest.mark.parametrize("length, fits", FITS.items())
def test_a_profile_whose_name_is_too_long_gets_no_start(length, fits):
    assert (robot_env.longest_path(of_profile(length)) <= robot_env.PATH_MAX) is fits
    assert (len(of_profile(length)) <= robot_env.ROOT_MAX) is fits, "what the sentence tells the IT"


def test_a_start_that_could_not_record_is_refused_and_says_what_the_it_can_do(place, tmp_path, monkeypatch):
    """Without it the recording stops after its first episode, in the middle of a lesson."""
    root = tmp_path / ("x" * robot_env.ROOT_MAX)
    long_one = robot_env.Place(root, root / "settings.json", place.kit)
    monkeypatch.setattr(policy, "long_paths", lambda: False)
    with pytest.raises(supervisor.Refused) as refusal:
        long_one.prepare(1)
    assert str(refusal.value) == texts_de.ROOT_TOO_LONG_DE.format(path=root, most=robot_env.ROOT_MAX) and not root.exists()
    monkeypatch.setattr(policy, "long_paths", lambda: True)
    assert long_one.prepare(1).environment["HF_DATASETS_CACHE"] == str(root / "c"), "the administrator's switch is the way out"


def test_the_sandbox_s_names(place):
    """C6-02: the container's SID is a function of its name alone; the control pipe is new for every start."""
    first, second = place.prepare(1).environment, place.prepare(1).environment
    assert first["CODE_PACKAGE_SID"] == second["CODE_PACKAGE_SID"] == sandbox.package_sid()
    pipes = {given["CODE_CONTROL_PIPE"] for given in (first, second)}
    assert len(pipes) == 2 and all(re.fullmatch(r"\\\\\.\\pipe\\edubotics-code-[A-Za-z0-9_-]{22,}", pipe) for pipe in pipes)


def test_no_module_of_the_tier_sets_a_variable():
    """F-20: a value that is set after the import that reads it is no value. The station sets them all, before the start."""
    writes = []
    for path in sorted((ENGINE / "edubotics_robot").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            targets = getattr(node, "targets", [getattr(node, "target", None)])
            for target in targets if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)) else []:
                if isinstance(target, ast.Subscript) and "environ" in ast.unparse(target.value):
                    writes.append((path.name, node.lineno))
            if isinstance(node, ast.Call) and re.search(r"environ\.(update|setdefault|pop|clear)|putenv", ast.unparse(node.func)):
                writes.append((path.name, node.lineno))
    assert writes == []
