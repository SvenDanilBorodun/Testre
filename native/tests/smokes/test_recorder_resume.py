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
* the dataset stored as on Windows (``--generations``, C5-05): edited by Daten's real engine, recorded on, edited
  again and recorded on once more, with every episode of the sessions and of the edits there at the end;
* the dataset with the tower camera's old window in its stamp (2.41.14, P8), in both layouts: a Start with the new window
  is refused before anything is written, also after a session of today, an edit and a repair behind it.

In both that record on, LeRobot's own way to the Hub, which carries no token, is never taken (C5-06 acceptance 6).
What x264 wrote into every MP4 is read afterwards. ``stack``; skipped on Windows until C5-08, like the smoke it uses.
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
    RECORD_SMOKE_SCRIPT, SERVER_PARENT, WINDOWS_UNTIL_C5_08, _run, _tails, _x264_options, spawn)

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

if mode == 'framing':
    from physical_ai_server import scene_provenance as stamps
    from physical_ai_server.data_processing import data_editor_v3 as editor, dataset_paths, dataset_sync
    import hashlib
    dataset = smoke.ROOT / 'smoke' / 'omx_f_alt'
    new_id, old_id, old_pi = (hashlib.sha256(stamps.FRAMING_TEMPLATES[n][1].format(q=q).encode()).hexdigest()[:12]
                              for n, q in ((2, 80), (0, 80), (0, 95)))
    stamps.write_stamp(dataset_paths.live_dir(dataset), old_id, 'windows')

    def robot_with(profile_id):
        smoke.DataManager._scene_camera_profile = staticmethod(
            lambda: {'profile': 'tower_v1', 'profile_id': profile_id, 'platform': 'windows'})

    def refused():
        robot_with(new_id)
        def tree():                         # with generations the first Start writes the pointer, before it judges
            return {str(p): p.read_bytes() for p in (smoke.ROOT / 'smoke').rglob('*')
                    if p.is_file() and p.name != 'current' and '.lock' not in p.name}
        before = tree()
        dm = smoke.DataManager(smoke.ROOT, 'omx_f', smoke.task('alt', warmup=0, episode=1, reset=0, n=1), upload_callback=None)
        dm._record_rule = 'grid'
        started = dm.check_lerobot_dataset(frame(0), smoke.JOINTS)
        return [started, 'anderen Bildausschnitt der Turm-Kamera' in dm._last_warning_message, tree() == before]

    def takes():
        return LeRobotDataset('smoke/omx_f_alt', root=dataset_paths.live_dir(dataset), video_backend='pyav').num_episodes
    said = {'as it came': refused()}
    robot_with(old_pi)
    session = smoke.Session(smoke.ROOT, 'alt', warmup=0, episode=1, reset=0, n=2, frame_fn=frame, record_rule='grid')
    session.run_for(30)
    assert session.completed and takes() == 4, session.warnings
    said['recorded on'] = refused()
    editor.delete_episodes_v3(str(dataset), [0])
    said['edited'] = refused()
    table = max((dataset_paths.live_dir(dataset) / 'meta' / 'episodes').rglob('*.parquet'))
    table.write_bytes(table.read_bytes()[:20])
    dataset_sync.session_marker_path(dataset).write_text('{}', encoding='utf-8')
    kept = editor.repair_dataset_v3(str(dataset), rebuild=True)['kept']
    said['repaired'] = refused()
    print(json.dumps({'said': said, 'kept': kept, 'takes': takes(), 'stamp': stamps.read_stamp(dataset_paths.live_dir(dataset)) == {
        'v': 1, 'scene_camera_profile': 'tower_v1', 'profile_id': old_id, 'platform': 'windows'}}))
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
def dataset(tmp_path):
    return Path(shutil.copytree(FLEET, tmp_path / "datasets" / "smoke" / NAME))


def _child(mode, tmp_path, *flags):
    result, _ = _run(spawn.python_argv("-c", CHILD, RECORD_SMOKE_SCRIPT, mode, SERVER_PARENT, *flags), tmp_path, BOUND_S,
                     EDUBOTICS_SMOKE_RUNTIME="native", EDUBOTICS_SMOKE_ROOT=str(tmp_path / "datasets"))
    return result


@pytest.mark.stack
@WINDOWS_UNTIL_C5_08
def test_a_fleet_dataset_survives_a_death_inside_the_checkpoint_and_keeps_its_quality(dataset, tmp_path):
    marker = dataset.with_name(f"{NAME}.session.json")
    died = _child("dies", tmp_path)
    assert died.returncode == 9 and marker.is_file(), _tails(died.stdout, died.stderr)
    # The episode the dead session had saved is there and whole.
    assert json.loads((dataset / "meta" / "info.json").read_text(encoding="utf-8"))["total_episodes"] == 3

    after = _child("records", tmp_path)
    assert after.returncode == 0, _tails(after.stdout, after.stderr)
    report = json.loads(after.stdout.splitlines()[-1])
    assert report == {"completed": True, "saved": 2, "warnings": [], "episodes": 5, "frames": 25 + 3 * 30, "asked": []}, report
    assert not marker.exists()
    x264 = _x264_options()
    videos = x264.of_every_video(dataset)
    assert len(videos) == 2 * 4 and all(v == x264.LEROBOT_051 for v in videos.values()), videos


def _refusal(mode, dataset, tmp_path) -> dict:
    """The child's report of a Start that must refuse ``dataset``, no byte of which it may change."""
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()}
    result = _child(mode, tmp_path)
    assert result.returncode == 0, _tails(result.stdout, result.stderr)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()} == before
    return json.loads(result.stdout.splitlines()[-1])


@pytest.mark.stack
@WINDOWS_UNTIL_C5_08
def test_a_codec_the_recorder_cannot_write_is_refused_without_a_call_into_lerobot(dataset, tmp_path):
    info = dataset / "meta" / "info.json"
    info.write_text(info.read_text(encoding="utf-8").replace('"h264"', '"vp9"'), encoding="utf-8")
    assert _refusal("refused", dataset, tmp_path) == {
        "started": False, "calls": [],
        "sentence": "Der Datensatz „alt“ wurde in einem Videoformat aufgenommen, das dieser Roboter nicht aufnimmt. "
                    "Wähle einen neuen Aufgabennamen."}


@pytest.mark.stack
@WINDOWS_UNTIL_C5_08
def test_a_dataset_whose_data_no_longer_loads_is_never_recorded_into(dataset, tmp_path):
    data = dataset / "data" / "chunk-000" / "file-000.parquet"
    data.write_bytes(data.read_bytes()[:-200])          # its footer is gone; the metadata is whole
    report = _refusal("unreadable", dataset, tmp_path)
    assert report["started"] is False and report["sentence"].startswith("Der Datensatz „alt“ auf dem Roboter ist "
                                                                        "beschädigt"), report


@pytest.mark.stack
@WINDOWS_UNTIL_C5_08
def test_a_dataset_in_generations_is_edited_and_recorded_on_and_loses_nothing(dataset, tmp_path):
    """The Start of an edited dataset once found no ``meta/`` in its folder and removed every recording of it."""
    (dataset / "meta" / "edubotics_record_rule.json").write_text('{"v":1,"record_rule":"grid"}', encoding="utf-8")
    result = _child("edited", tmp_path, "--generations")
    assert result.returncode == 0, _tails(result.stdout, result.stderr)
    report = json.loads(result.stdout.splitlines()[-1])
    whole = {"edited": True, "kept": True, "new": 2, "warnings": []}
    names = [step["in"] for step in report["steps"]]
    assert report == {"episodes": 4, "asked": [], "steps": [
        {**whole, "in": name, "folder": ["current", name]} for name in names]}, report
    assert len(set(names)) == 2 and all(name.startswith("gen-") for name in names), "each edit makes a content of its own"
    assert (dataset.with_name(f"{NAME}.sync.json")).is_file() and not dataset.with_name(f"{NAME}.session.json").exists()


@pytest.mark.stack
@WINDOWS_UNTIL_C5_08
@pytest.mark.parametrize("layout", [(), ("--generations",)], ids=["today", "generations"])
def test_the_towers_two_windows_never_meet_in_a_dataset_whatever_happened_to_it(dataset, tmp_path, layout):
    result = _child("framing", tmp_path, *layout)
    assert result.returncode == 0, _tails(result.stdout, result.stderr)
    refused = [False, True, True]           # not started, in its own words, nothing changed
    assert json.loads(result.stdout.splitlines()[-1]) == {
        "said": {when: refused for when in ("as it came", "recorded on", "edited", "repaired")},
        "kept": 3, "takes": 3, "stamp": True}
