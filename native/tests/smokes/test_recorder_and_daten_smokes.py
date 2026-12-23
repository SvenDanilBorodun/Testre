# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder and Daten smokes on the native stack (spec C, C4-05b; main spec K13).

C4-00 took the smokes that ran inside the ROS images away from ``main``; here they run on the native stack, so the
proof runs them on every pull request that touches them, on its Linux leg and (C5-08) as a standard user on Windows.
Each script runs in a child interpreter of the stack (``python -X utf8 -I``, ``HF_HUB_OFFLINE=1``) in the folder of a
student called Jörg Müller, with the native app's names below it (``user_root``), and the test holds its exit code and
the scenarios it reports:

* the recorder smoke (``reference_paths.RECORD_FSM_SMOKE``) with ``EDUBOTICS_SMOKE_RUNTIME=native``: one verdict
  line per scenario, in exactly the order ``test_smoke_modes.py`` holds its ``main()`` to (today's list with the
  two control scenarios in place of the two signal ones), every one ``[OK]``, and its last line the PASS line. The
  control scenarios start the recording child as the station starts the robot tier and stop it with ``shutdown``
  or by closing its control channel; each then checks on disk what the signal scenarios check (acceptance 3);
  It runs a second time with ``--generations`` (C5-05): every dataset stored as on Windows. Every dataset it leaves
  is then the recorder profile's (spec C, C5-00 acceptance 3), read from what x264 wrote
  into each MP4 and from ``info.json``, and has the columns of the dataset the cross-version fence trains: the
  product's ``DataManager`` decides them here, a list written by hand there;
* the Daten smoke (``reference_paths.DATEN_SMOKE``): its one JSON line says ``ok`` with no failure and times each of
  its 17 scenarios. Its second run, ``--generations``, also has a second process hold one mp4 and one parquet of four
  datasets open. That script puts nothing on ``sys.path``: its child gets the server package's directory in its own
  code (a ``-c`` launcher that runs the script with ``runpy`` as ``python <script>`` does), never through
  PYTHONPATH, which the staged Windows interpreter ignores.

Both take a smoke's own verdicts, which are only as good as its verdict code: ``test_smoke_modes.py`` pins every
statement of both scripts.

``stack``: without the native stack (LeRobot 0.6.1, PyAV, pyarrow) the scripts fail and so does the test; it never
skips for a missing package. Each run is a process tree of its own (a session; on Windows the product's Job Object), so
a bound that fires ends the smoke's own children with it; before that the smoke writes every thread's stack. No file it
makes may have a longer path than a school PC takes, which GitHub's machines would let pass.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_proc import jobs, spawn  # noqa: E402

sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

RECORD_SMOKE_SCRIPT = reference_paths.abspath(reference_paths.RECORD_FSM_SMOKE)
# info.json's encoder settings of the default profile (record_profiles.RECORD_PROFILES['h264']).
RECORDER_PROFILE = {"video.codec": "h264", "video.pix_fmt": "yuv420p", "video.g": 2, "video.crf": 21,
                    "video.preset": "veryfast", "video.extra_options": {"tune": "psnr"}}
FENCE_DATASET = REPO / "native" / "tests" / "fixtures" / "v1_dataset_061"
DATEN_SMOKE_SCRIPT = reference_paths.abspath(reference_paths.DATEN_SMOKE)
SERVER_PARENT = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)

_MODES = importlib.util.spec_from_file_location("_smoke_modes",
                                                Path(__file__).resolve().parents[1] / "test_smoke_modes.py")
smoke_modes = importlib.util.module_from_spec(_MODES)
_MODES.loader.exec_module(smoke_modes)
RECORDER_SCENARIOS = [smoke_modes.SWAPS.get(name, name) for name in smoke_modes.TODAY]
# The Daten smoke's scenarios, in its order; its JSON line times each as ``<name>_s``.
DATEN_SCENARIOS = ["fixture", "digest", "delete", "split", "merge", "verify", "clips", "r2", "unaligned", "stats",
                   "rollover", "keep_both", "still", "integrity", "repair", "hints", "private_sync"]

# The slowest runs measured (native/ci/README.md, C4-05b): 388 s and 26 s in Docker with the Linux locks, amd64
# emulated under a 2-CPU quota (a workstation: 125 s and 15.5 s). Twice that is 776 s and 52 s; the bounds leave a
# runner not measured yet more room, and together they stay inside the Linux leg's 60 minutes after its slowest run so
# far (34.6 minutes, run 49367904649).
RECORDER_BOUND_S = 900
DATEN_BOUND_S = 300
END_S = 60                 # for the output of a run that was ended
DUMP_S = 20                # before its bound a run writes where each of its threads stands
VERDICT = re.compile(r"^\[(OK|FAIL)\] (\w+): ")
# A smoke run as ``python <script>`` runs it: its directory is not on the path, the folders of the second argument are.
LAUNCHER = ("import faulthandler, os, runpy, sys\n"
            "faulthandler.dump_traceback_later(float(sys.argv[1]))\n"
            "sys.path[:0] = filter(None, sys.argv[2].split(os.pathsep))\n"
            "sys.argv = sys.argv[3:]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n")
# What every encoded video writes to stderr (a dozen lines each): a failure's own words would drown in it.
CODEC_CHATTER = re.compile(r"^(\[(libx26[45]|swscaler|mp4|hevc) @ |x265 \[)")
# A PC takes paths of 259 characters unless its administrator lifts that (GitHub's machines have). The longest name of
# a local Windows account has 20.
MAX_PATH = 260
LONGEST_USER_ROOT = "C:\\Users\\" + "x" * 20 + "\\AppData\\Local\\EduBoticsStation"
# Each smoke runs with its datasets as the image stores them and as Windows does (C5-05); on Windows only so.
LAYOUTS = ["--generations"] if sys.platform == "win32" else ["", "--generations"]
IN_BOTH_LAYOUTS = pytest.mark.parametrize("layout", LAYOUTS, ids=[flag.strip("-") or "today" for flag in LAYOUTS])


def _start(argv: list[str], **options) -> subprocess.Popen:
    """``argv`` as a process tree of its own that ``_end`` ends. (``platform_compat.start_worker`` lowers the priority,
    and ``spawn_child``'s Job is the one of all of a parent's children.)"""
    if sys.platform != "win32":
        return subprocess.Popen(argv, start_new_session=True, **options)
    process = subprocess.Popen(argv, creationflags=spawn.CREATE_NO_WINDOW | spawn.CREATE_SUSPENDED, **options)
    try:
        process.job = jobs.new_job()
        jobs.adopt_suspended(process._handle, process.pid, process.job)
    except BaseException:
        spawn.abandon(process)
        raise
    return process


def _end(process: subprocess.Popen) -> None:
    os.killpg(process.pid, signal.SIGKILL) if sys.platform != "win32" else jobs.terminate(process.job)


def _run(argv: list[str], user_root: Path, bound_s: float, **environment) -> tuple[subprocess.CompletedProcess, float]:
    """``argv`` as a process tree of its own with a Hugging Face home in ``user_root``; its output as text (``\\r\\n``
    read as a line end). A run past ``bound_s`` is killed with every process it started and fails the test."""
    temp = user_root / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HOME=str(user_root / "hf"), TMPDIR=str(temp), TEMP=str(temp),
               TMP=str(temp), **environment)
    started = time.monotonic()
    process = _start(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                     encoding="utf-8", errors="replace", env=env)
    try:
        stdout, stderr = process.communicate(timeout=bound_s)
    except subprocess.TimeoutExpired:
        _end(process)
        stdout, stderr = process.communicate(timeout=END_S)
        pytest.fail(f"it ran past {bound_s} s: {argv[-3:]}\n" + _tails(stdout, stderr, user_root))
    result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    return result, time.monotonic() - started


def _script(path: str, *arguments: str, bound_s: float, folders=()) -> list[str]:
    return spawn.python_argv("-c", LAUNCHER, str(bound_s - DUMP_S), os.pathsep.join(folders), path, *arguments)


def _tails(stdout: str, stderr: str, user_root: Path) -> str:
    said = [line for line in stderr.splitlines() if not CODEC_CHATTER.match(line)]
    left = [f"{p.stat().st_size:>9} {p.relative_to(user_root)}" for p in sorted((user_root / "datasets").rglob("*"))
            if p.is_file()]
    return ("--- stdout (tail) ---\n" + "\n".join(stdout.splitlines()[-80:])
            + "\n--- stderr (tail, without the codecs' lines) ---\n" + "\n".join(said[-150:])
            + "\n--- the files it left ---\n" + "\n".join(left))


def _on_a_school_pc(path: Path, user_root: Path) -> str:
    """``path`` as it reads below the longest user root. Hugging Face's cache names a lock after its folder's path."""
    as_a_name = os.path.splitdrive(user_root)[1].replace(os.sep, "_")
    return (str(path).replace(str(user_root), LONGEST_USER_ROOT)
            .replace(as_a_name, LONGEST_USER_ROOT[2:].replace("\\", "_")))


def _too_long(user_root: Path) -> list[str]:
    return [p for p in (_on_a_school_pc(path, user_root) for path in user_root.rglob("*")) if len(p) >= MAX_PATH]


@pytest.mark.depsfree
def test_no_smoke_runs_as_an_administrator_of_windows(request, monkeypatch):
    import ctypes
    from types import SimpleNamespace
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: 1)), raising=False)
    with pytest.raises(AssertionError, match="as a standard user"):
        request.getfixturevalue("user_root")


@pytest.mark.depsfree
def test_a_smoke_past_its_bound_is_ended_with_every_process_it_started(tmp_path):
    """A smoke's own children hold its output pipes (the shutdown and hard-kill children do), so killing the smoke
    alone would leave ``communicate()`` waiting for them (bpo-31935) and the leg would run into its own limit. Here a
    grandchild holds stdout for 30 s: the bound of 1 s must end both long before that."""
    hold_s = 30
    holds_its_pipes = ("import subprocess, sys, time\n"
                       f"subprocess.Popen([sys.executable, '-c', 'import time; time.sleep({hold_s})'])\n"
                       f"time.sleep({hold_s})\n")
    started = time.monotonic()
    with pytest.raises(pytest.fail.Exception, match="ran past 1 s"):
        _run([sys.executable, "-c", holds_its_pipes], tmp_path, 1)
    assert time.monotonic() - started < hold_s / 3


@pytest.mark.depsfree
def test_an_overdue_smoke_says_where_it_stands_and_what_it_left(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "DUMP_S", 2)
    (tmp_path / "datasets").mkdir()
    (tmp_path / "datasets" / "half.mp4").write_bytes(b"x" * 7)
    script = tmp_path / "stands.py"
    script.write_text("import sys, time\nprint('[libx264 @ 0x1] kb/s:1', file=sys.stderr)\n"
                      "def stands_still():\n    time.sleep(60)\nstands_still()\n", encoding="utf-8")
    with pytest.raises(pytest.fail.Exception) as said:
        _run(_script(str(script), bound_s=4), tmp_path, 4)
    said = str(said.value)
    assert " in stands_still" in said and "7 half.mp4" in said.replace(f"datasets{os.sep}", "") and "libx264" not in said


@pytest.mark.depsfree
def test_a_path_is_judged_as_long_as_it_gets_on_a_school_pc(tmp_path):
    folder = Path(*tmp_path.parts, "hf")
    named_after_it = os.path.splitdrive(folder)[1].replace(os.sep, "_")
    longest = len(LONGEST_USER_ROOT)
    assert longest == 60 and len(_on_a_school_pc(folder, tmp_path)) == longest + 3
    assert len(_on_a_school_pc(folder / f"{named_after_it}.lock", tmp_path)) == 2 * (longest + 3) - 2 + 6


def _x264_options():
    """The server suite's reader of what x264 wrote (it imports PyAV, so only where the stack is)."""
    sys.path.insert(0, str(Path(SERVER_PARENT) / "test"))
    import x264_options
    return x264_options


def _columns(meta: dict) -> list:
    """``info.json``'s columns in their order, with type, shape and names; not how large a picture is and of the arm's
    joints only how many, not their names, which differ between the smoke's robot and the fence's."""
    columns = []
    for name, column in meta["features"].items():
        shape, names = column["shape"], column["names"]
        if column["dtype"] == "video":
            shape = shape[2:]
        elif name in ("observation.state", "action"):
            shape, names = shape == [len(names)], f"{len(names)} joints"
        columns.append((name, column["dtype"], shape, names))
    return columns


@pytest.mark.depsfree
def test_the_columns_tell_an_arm_with_another_number_of_joints():
    """A recorder that writes five joints where the fence trains six has other columns, however they are called."""
    def meta(joints):
        arm = {"dtype": "float32", "shape": [joints], "names": [f"j{i}" for i in range(joints)]}
        return {"features": {"observation.state": arm, "action": arm}}
    assert _columns(meta(6)) == _columns(meta(6)) != _columns(meta(5))


def _written(datasets: Path) -> dict:
    """{dataset: (codebase version, each camera's settings in info.json, each MP4's x264 options, the columns, the
    folder with its files)} of what was saved."""
    found = {}
    for info in datasets.glob("*/*/**/meta/info.json"):                 # in the dataset's folder or its generation
        root, meta = info.parents[1], json.loads(info.read_text(encoding="utf-8"))
        if meta["total_episodes"]:
            cameras = [f["info"] for f in meta["features"].values() if f["dtype"] == "video"]
            found[info.relative_to(datasets).parts[1]] = (
                meta["codebase_version"], [{k: c.get(k) for k in RECORDER_PROFILE} for c in cameras],
                list(_x264_options().of_every_video(root).values()), _columns(meta), root)
    return found


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_the_recorder_smoke_passes_on_the_native_runtime(user_root, record_property, layout):
    result, seconds = _run(_script(RECORD_SMOKE_SCRIPT, *filter(None, [layout]), bound_s=RECORDER_BOUND_S), user_root,
                           RECORDER_BOUND_S, EDUBOTICS_SMOKE_RUNTIME="native",
                           EDUBOTICS_SMOKE_ROOT=str(user_root / "datasets"))
    record_property("seconds", round(seconds, 1))
    lines = result.stdout.splitlines()
    verdicts = [match.groups() for match in map(VERDICT.match, lines) if match]
    failed = [line for line in lines if line.startswith("[FAIL]")]
    detail = "\n".join(failed + [_tails(result.stdout, result.stderr, user_root)])
    assert result.returncode == 0, detail
    assert [name for _, name in verdicts] == RECORDER_SCENARIOS, detail
    assert all(verdict == "OK" for verdict, _ in verdicts), detail
    assert lines[-1] == "SMOKE RESULT: PASS", detail
    written = _written(user_root / "datasets")
    assert len(written) >= 12, sorted(written)       # every scenario that keeps an episode, each in its own dataset
    trained = _columns(json.loads((FENCE_DATASET / "meta" / "info.json").read_text(encoding="utf-8")))
    for name, (version, cameras, videos, columns, root) in written.items():
        assert root.name.startswith("gen-") == bool(layout), f"{name} is stored in {root}"
        assert version == "v3.0" and cameras == [RECORDER_PROFILE] * 2, (name, version, cameras)
        assert videos and all(v == _x264_options().PSNR_VERYFAST_CRF21 for v in videos), (name, videos)
        assert columns == trained, f"{name}: the fence trains other columns than the recorder writes"
    assert _too_long(user_root) == []


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_the_daten_smoke_passes_on_the_native_stack(user_root, record_property, layout):
    result, seconds = _run(_script(DATEN_SMOKE_SCRIPT, *filter(None, [layout]), bound_s=DATEN_BOUND_S,
                                   folders=[SERVER_PARENT]), user_root, DATEN_BOUND_S)
    record_property("seconds", round(seconds, 1))
    detail = _tails(result.stdout, result.stderr, user_root)
    assert result.returncode == 0, detail
    report = json.loads(result.stdout.splitlines()[-1])
    assert report["ok"] is True and report["failed"] == [], detail
    assert [key[:-len("_s")] for key in report if key.endswith("_s")] == \
        DATEN_SCENARIOS + (["held"] if layout else []), report
    if layout:
        assert report["held_datasets"] == 4, report
