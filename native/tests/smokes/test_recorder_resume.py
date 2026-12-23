# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A dataset of the fleet on the native recorder (spec C, C5-00 acceptance 4), through the product's own Start.

The server suite's ``fixtures/lerobot_051_dataset`` (written by a 2.41 robot, LeRobot 0.5.1) is recorded into by the
real DataManager on LeRobot 0.6.1, driven by the recorder smoke's ``Session``, each step in a process of its own:

* a session whose process dies between a checkpoint's ``finalize()`` and its ``resume()``, the one moment the dataset
  is closed and the session is not over;
* the next Start, which finds the crash marker, judges the dataset intact and records two more episodes;
* a dataset in a codec the recorder cannot write: refused in German with no call into LeRobot at all;
* a dataset whose data file no longer loads: refused in German, though LeRobot's own ``resume()``, which reads the
  metadata alone, would record into it;
* a session killed in the middle of a take, whose leftovers another program holds open at the next Start (C5-08), which
  goes on beside them; the Start after it removes them;
* the dataset stored as on Windows (``--generations``, C5-05): edited by Daten's real engine, recorded on, edited
  again and recorded on once more, with every episode of the sessions and of the edits there at the end.

In both that record on, LeRobot's own way to the Hub, which carries no token, is never taken (C5-06 acceptance 6).
What x264 wrote into every MP4 is read afterwards. The first three run in both layouts, on Windows in its own (``stack``).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_recorder_and_daten_smokes import (  # noqa: E402
    IN_BOTH_LAYOUTS, RECORD_SMOKE_SCRIPT, SERVER_PARENT, _run, _tails, _x264_options, spawn)

FLEET = Path(SERVER_PARENT) / "test" / "fixtures" / "lerobot_051_dataset" / "lena" / "omx_f_alt"
BOUND_S = 180      # measured 7 s for the longest child on a workstation (Apple M5 Pro)
# The dataset of task 'alt' of user 'smoke' on an omx_f: where Session's DataManager looks for it.
NAME = "omx_f_alt"

CHILD = r"""
import importlib.util, json, os, sys
script, mode = sys.argv[1:3]
spec = importlib.util.spec_from_file_location('record_fsm_smoke', script)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
import numpy as np
from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
from lerobot.datasets.lerobot_dataset import LeRobotDataset
sys.path.append(os.path.join(sys.argv[3], 'test'))
import lerobot_hub_spy as spy
spy.install()

def frame(i):
    image = np.full((48, 64, 3), (i * 37) % 200, dtype=np.uint8)
    return {'gripper': image, 'scene': image}

if mode in ('refused', 'unreadable'):
    calls = []
    for owner, name in ((LeRobotDataset, '__init__'), (LeRobotDataset, 'resume'), (LeRobotDatasetMetadata, '__init__')):
        if mode == 'refused':
            setattr(owner, name, lambda *a, _n=f'{owner.__name__}.{name}', **k: calls.append(_n))
    dm = smoke.DataManager(smoke.ROOT, 'omx_f', smoke.task('alt', warmup=0, episode=1, reset=0, n=1), upload_callback=None)
    dm._record_rule = 'grid'
    started = dm.check_lerobot_dataset(frame(0), smoke.JOINTS)
    print(json.dumps({'started': started, 'sentence': dm._last_warning_message, 'calls': calls}))
    sys.exit(0)

if mode == 'edited':
    from physical_ai_server.data_processing import data_editor_v3 as editor, dataset_paths, v3_surgery
    dataset = smoke.ROOT / 'smoke' / 'omx_f_alt'

    def episodes():
        source = v3_surgery.Source(dataset_paths.live_dir(dataset))
        return [v3_surgery.episode_identity(source, e) for e in range(len(source.episodes))]

    steps = []
    for _ in range(2):
        before = episodes()
        editor.delete_episodes_v3(str(dataset), [0])
        edited = episodes()
        session = smoke.Session(smoke.ROOT, 'alt', warmup=0, episode=1, reset=0, n=2, frame_fn=frame, record_rule='grid')
        session.run_for(30)
        after = episodes()
        steps.append({'edited': edited == before[1:], 'kept': after[:len(edited)] == edited, 'new': len(after) - len(edited),
                      'warnings': session.warnings, 'in': dataset_paths.live_dir(dataset).name,
                      'folder': sorted(os.listdir(dataset))})
    v3_surgery.integrity(dataset_paths.live_dir(dataset))
    print(json.dumps({'steps': steps, 'episodes': len(after), 'asked': spy.ASKED}))
    sys.exit(0)

if mode == 'killed':
    session = smoke.Session(smoke.ROOT, 'alt', warmup=0, episode=1, reset=0, n=5, frame_fn=frame)
    session.run_while(lambda: session.dm._record_episode_count < 1 or session.dm._buffer_size() < 10)
    os.kill(os.getpid(), 9)                                  # Windows' TerminateProcess
if mode == 'dies':
    smoke.LeRobotDatasetWrapper.reopen = lambda self: os._exit(9)
session = smoke.Session(smoke.ROOT, 'alt', warmup=0, episode=1, reset=0, n=2, frame_fn=frame, record_rule='grid')
session.run_for(30)
loaded = LeRobotDataset('smoke/omx_f_alt', root=session.dm._save_path, video_backend='pyav')
loaded[0], loaded[loaded.num_frames - 1]
print(json.dumps({'completed': session.completed, 'saved': session.dm._record_episode_count, 'warnings': session.warnings,
                  'episodes': loaded.num_episodes, 'frames': loaded.num_frames, 'asked': spy.ASKED}))
"""


@pytest.fixture
def dataset(user_root):
    return Path(shutil.copytree(FLEET, user_root / "datasets" / "smoke" / NAME))


def _child(mode, user_root, layout):
    result, _ = _run(spawn.python_argv("-c", CHILD, RECORD_SMOKE_SCRIPT, mode, SERVER_PARENT, *filter(None, [layout])),
                     user_root, BOUND_S,
                     EDUBOTICS_SMOKE_RUNTIME="native", EDUBOTICS_SMOKE_ROOT=str(user_root / "datasets"))
    return result


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_fleet_dataset_survives_a_death_inside_the_checkpoint_and_keeps_its_quality(dataset, user_root, layout):
    marker = dataset.with_name(f"{NAME}.session.json")
    died = _child("dies", user_root, layout)
    assert died.returncode == 9 and marker.is_file(), _tails(died.stdout, died.stderr, user_root)
    # The episode the dead session had saved is there and whole.
    assert json.loads((dataset / "meta" / "info.json").read_text(encoding="utf-8"))["total_episodes"] == 3

    after = _child("records", user_root, layout)
    assert after.returncode == 0, _tails(after.stdout, after.stderr, user_root)
    report = json.loads(after.stdout.splitlines()[-1])
    assert report == {"completed": True, "saved": 2, "warnings": [], "episodes": 5, "frames": 25 + 3 * 30, "asked": []}, report
    assert not marker.exists()
    x264 = _x264_options()
    videos = x264.of_every_video(dataset)
    assert len(videos) == 2 * 4 and all(v == x264.LEROBOT_051 for v in videos.values()), videos


@pytest.mark.stack
def test_a_start_goes_on_beside_leftovers_another_program_holds(dataset, user_root):
    """On Windows nobody removes a file that a scanner or a player has open without sharing its deletion, as Python's
    own ``open`` does not. Elsewhere the first Start clears them."""
    killed = _child("killed", user_root, "--generations")
    left = sorted(dataset.glob("tmp*/*_streaming.mp4"))
    assert abs(killed.returncode) == 9 and len(left) == 2, _tails(killed.stdout, killed.stderr, user_root)
    holds = [open(path, "rb") for path in left]
    for episodes, held in ((5, sys.platform == "win32"), (7, False)):
        after = _child("records", user_root, "--generations")
        assert after.returncode == 0, _tails(after.stdout, after.stderr, user_root)
        report = json.loads(after.stdout.splitlines()[-1])
        assert (report["completed"], report["warnings"], report["episodes"]) == (True, [], episodes), report
        assert [path.exists() for path in left] == [held] * 2
        for program in holds:
            program.close()
    assert not dataset.with_name(f"{NAME}.session.json").exists()


def _refusal(mode, dataset, user_root, layout) -> dict:
    """The child's report of a Start that must refuse ``dataset``, no byte of which it may change."""
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()}
    result = _child(mode, user_root, layout)
    assert result.returncode == 0, _tails(result.stdout, result.stderr, user_root)
    after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()}
    if layout:
        after.pop(dataset / "current")                  # a dataset that came without its pointer has one now
    assert after == before
    return json.loads(result.stdout.splitlines()[-1])


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_codec_the_recorder_cannot_write_is_refused_without_a_call_into_lerobot(dataset, user_root, layout):
    info = dataset / "meta" / "info.json"
    info.write_text(info.read_text(encoding="utf-8").replace('"h264"', '"vp9"'), encoding="utf-8")
    assert _refusal("refused", dataset, user_root, layout) == {
        "started": False, "calls": [],
        "sentence": "Der Datensatz „alt“ wurde in einem Videoformat aufgenommen, das dieser Roboter nicht aufnimmt. "
                    "Wähle einen neuen Aufgabennamen."}


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_dataset_whose_data_no_longer_loads_is_never_recorded_into(dataset, user_root, layout):
    data = dataset / "data" / "chunk-000" / "file-000.parquet"
    data.write_bytes(data.read_bytes()[:-200])          # its footer is gone; the metadata is whole
    report = _refusal("unreadable", dataset, user_root, layout)
    assert report["started"] is False and report["sentence"].startswith("Der Datensatz „alt“ auf dem Roboter lässt "
                                                                        "sich nicht öffnen"), report


@pytest.mark.stack
def test_a_dataset_in_generations_is_edited_and_recorded_on_and_loses_nothing(dataset, user_root):
    """The Start of an edited dataset once found no ``meta/`` in its folder and removed every recording of it."""
    (dataset / "meta" / "edubotics_record_rule.json").write_text('{"v":1,"record_rule":"grid"}', encoding="utf-8")
    result = _child("edited", user_root, "--generations")
    assert result.returncode == 0, _tails(result.stdout, result.stderr, user_root)
    report = json.loads(result.stdout.splitlines()[-1])
    whole = {"edited": True, "kept": True, "new": 2, "warnings": []}
    names = [step["in"] for step in report["steps"]]
    assert report == {"episodes": 4, "asked": [], "steps": [
        {**whole, "in": name, "folder": ["current", name]} for name in names]}, report
    assert len(set(names)) == 2 and all(name.startswith("gen-") for name in names), "each edit makes a content of its own"
    assert (dataset.with_name(f"{NAME}.sync.json")).is_file() and not dataset.with_name(f"{NAME}.session.json").exists()
