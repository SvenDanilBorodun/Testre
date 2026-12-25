# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder and Daten smokes on the native stack (spec C, C4-05b; main spec K13).

C4-00 took the smokes that ran inside the ROS images away from ``main``; here they run on the native stack, so the
proof's Linux leg runs them on every pull request. Each script runs in a child interpreter of the stack (``python
-X utf8 -I``, ``HF_HUB_OFFLINE=1``, a dataset root and a Hugging Face home of its own), and the test holds its exit
code and the scenarios it reports:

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
skips for a missing package. The recorder smoke is skipped on Windows until C5-08. Each run gets its own session, so
a bound that fires ends the smoke's own children with it.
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
from edubotics_proc import spawn  # noqa: E402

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
VERDICT = re.compile(r"^\[(OK|FAIL)\] (\w+): ")
# The Daten smoke run as ``python <script>`` runs it: its directory is not on the path, the server package's is.
LAUNCHER = ("import runpy, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "sys.argv = sys.argv[2:]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n")
WINDOWS_UNTIL_C5_08 = pytest.mark.skipif(sys.platform == "win32", reason=(
    "C5-08 runs the recorder smoke on the Windows leg, once the token lives in memory (C5-06) too"))
# Each smoke runs with its datasets as the image stores them and as Windows does (C5-05).
IN_BOTH_LAYOUTS = pytest.mark.parametrize("layout", [
    pytest.param("", id="today", marks=pytest.mark.skipif(sys.platform == "win32", reason="the image's layout, which Windows never has")),
    pytest.param("--generations", id="generations")])


def _run(argv: list[str], tmp_path: Path, bound_s: float, **environment) -> tuple[subprocess.CompletedProcess, float]:
    """``argv`` in a session of its own with a Hugging Face home under ``tmp_path``; its output as text (``\\r\\n``
    read as a line end). A run past ``bound_s`` is killed with every process of its session and fails the test."""
    env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HOME=str(tmp_path / "hf"), **environment)
    started = time.monotonic()
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", env=env, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=bound_s)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL) if os.name == "posix" else process.kill()
        stdout, stderr = process.communicate()
        pytest.fail(f"{Path(argv[-1]).name} ran past {bound_s} s\n" + _tails(stdout, stderr))
    result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    return result, time.monotonic() - started


def _tails(stdout: str, stderr: str) -> str:
    return ("--- stdout (tail) ---\n" + "\n".join(stdout.splitlines()[-80:])
            + "\n--- stderr (tail) ---\n" + "\n".join(stderr.splitlines()[-60:]))


@pytest.mark.depsfree
@WINDOWS_UNTIL_C5_08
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
@WINDOWS_UNTIL_C5_08
@IN_BOTH_LAYOUTS
def test_the_recorder_smoke_passes_on_the_native_runtime(tmp_path, record_property, layout):
    result, seconds = _run(spawn.python_argv(RECORD_SMOKE_SCRIPT, *filter(None, [layout])), tmp_path, RECORDER_BOUND_S,
                           EDUBOTICS_SMOKE_RUNTIME="native", EDUBOTICS_SMOKE_ROOT=str(tmp_path / "datasets"))
    record_property("seconds", round(seconds, 1))
    lines = result.stdout.splitlines()
    verdicts = [match.groups() for match in map(VERDICT.match, lines) if match]
    failed = [line for line in lines if line.startswith("[FAIL]")]
    detail = "\n".join(failed + [_tails(result.stdout, result.stderr)])
    assert result.returncode == 0, detail
    assert [name for _, name in verdicts] == RECORDER_SCENARIOS, detail
    assert all(verdict == "OK" for verdict, _ in verdicts), detail
    assert lines[-1] == "SMOKE RESULT: PASS", detail
    written = _written(tmp_path / "datasets")
    assert len(written) >= 12, sorted(written)       # every scenario that keeps an episode, each in its own dataset
    trained = _columns(json.loads((FENCE_DATASET / "meta" / "info.json").read_text(encoding="utf-8")))
    for name, (version, cameras, videos, columns, root) in written.items():
        assert root.name.startswith("gen-") == bool(layout), f"{name} is stored in {root}"
        assert version == "v3.0" and cameras == [RECORDER_PROFILE] * 2, (name, version, cameras)
        assert videos and all(v == _x264_options().PSNR_VERYFAST_CRF21 for v in videos), (name, videos)
        assert columns == trained, f"{name}: the fence trains other columns than the recorder writes"


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_the_daten_smoke_passes_on_the_native_stack(tmp_path, record_property, layout):
    result, seconds = _run(
        spawn.python_argv("-c", LAUNCHER, SERVER_PARENT, DATEN_SMOKE_SCRIPT, *filter(None, [layout])), tmp_path,
        DATEN_BOUND_S)
    record_property("seconds", round(seconds, 1))
    detail = _tails(result.stdout, result.stderr)
    assert result.returncode == 0, detail
    report = json.loads(result.stdout.splitlines()[-1])
    assert report["ok"] is True and report["failed"] == [], detail
    assert [key[:-len("_s")] for key in report if key.endswith("_s")] == \
        DATEN_SCENARIOS + (["held"] if layout else []), report
    if layout:
        assert report["held_datasets"] == 4, report
