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
* a session killed inside a save, when half of its take is on the disk: with the note of 2026-12-23 the next Start takes that
  half back and says so; with a marker of a release before it, it refuses, and „Reparieren“ is the way on;
* a file that another program holds while the recorder needs it, for two seconds: the lesson goes on and loses nothing;
* the dataset stored as on Windows (``--generations``, C5-05): edited by Daten's real engine, recorded on, edited
  again and recorded on once more, with every episode of the sessions and of the edits there at the end;
* the dataset with the tower camera's old window in its stamp (2.41.14, P8), in both layouts: a Start with the new window
  is refused before anything is written, also after a session of today, an edit and a repair behind it.

Whatever is recorded is read back by LeRobot's own loader and compared with what was shown: every picture of both cameras,
what the arm said and what it was told. What x264 wrote into every MP4 is read afterwards. Nobody asks the Hub (C5-06
acceptance 6; ``conftest.py``). In both layouts, on Windows in its own (``stack``).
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
READING, WRITING, REMOVAL = 1, 2, 4               # what CreateFileW calls FILE_SHARE_*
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
from physical_ai_server.data_processing import data_editor_v3 as editor, dataset_paths, dataset_sync, v3_surgery
DATASET = smoke.ROOT / 'smoke' / 'omx_f_alt'

def frame(i):
    # another one with every tick, and no picture of one camera could be one of the other
    return {camera: np.full((48, 64, 3), grey, dtype=np.uint8)
            for camera, grey in (('gripper', i * 37 % 100), ('scene', 120 + i * 53 % 100))}

def lesson(n=2, **rest):
    session = smoke.Session(smoke.ROOT, 'alt', warmup=0, episode=1, reset=0, n=n, frame_fn=frame, **rest)
    record = session.dm.record                               # what the arm says and what it is told differ
    session.dm.record = lambda images, state, action: record(images=images, state=state, action=[a + 1 for a in action])
    return session

def not_as_shown(loaded, recorded):
    # the rows of the last ``recorded`` frames that are not what was shown and done; the arm's angle is the tick's number
    wrong, last = [], 0
    for n in range(loaded.num_frames - recorded, loaded.num_frames):
        row = loaded[n]
        says, told = row['observation.state'].numpy(), row['action'].numpy()
        tick = round(float(says[0]) * 100)
        off = [abs(float(row[f'observation.images.{c}'].mean()) * 255 - grey[0, 0, 0]) for c, grey in frame(tick).items()]
        next_one = tick == last + 1 or (tick > last and int(row['frame_index']) == 0)
        if not (next_one and max(off) < 3 and np.allclose(says, tick / 100) and np.allclose(told, 1 + tick / 100)):
            wrong.append([n, tick, off, says.tolist(), told.tolist()])
        last = tick
    return wrong[:5]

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

if mode == 'repaired':
    print(json.dumps(editor.repair_dataset_v3(str(DATASET))))
    sys.exit(0)

if mode == 'framing':
    from physical_ai_server import scene_provenance as stamps
    import hashlib
    new_id, old_id, old_pi = (hashlib.sha256(stamps.FRAMING_TEMPLATES[n][1].format(q=q).encode()).hexdigest()[:12]
                              for n, q in ((2, 80), (0, 80), (0, 95)))
    stamps.write_stamp(dataset_paths.live_dir(DATASET), old_id, 'windows')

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
        return LeRobotDataset('smoke/omx_f_alt', root=dataset_paths.live_dir(DATASET), video_backend='pyav').num_episodes
    said = {'as it came': refused()}
    robot_with(old_pi)
    session = lesson(record_rule='grid')
    session.run_for(30)
    assert session.completed and takes() == 4, session.warnings
    said['recorded on'] = refused()
    editor.delete_episodes_v3(str(DATASET), [0])
    said['edited'] = refused()
    table = max((dataset_paths.live_dir(DATASET) / 'meta' / 'episodes').rglob('*.parquet'))
    table.write_bytes(table.read_bytes()[:20])
    dataset_sync.session_marker_path(DATASET).write_text('{}', encoding='utf-8')
    kept = editor.repair_dataset_v3(str(DATASET), rebuild=True)['kept']
    said['repaired'] = refused()
    print(json.dumps({'said': said, 'kept': kept, 'takes': takes(), 'stamp': stamps.read_stamp(dataset_paths.live_dir(DATASET)) == {
        'v': 1, 'scene_camera_profile': 'tower_v1', 'profile_id': old_id, 'platform': 'windows'}}))
    sys.exit(0)

if mode == 'edited':
    def episodes():
        source = v3_surgery.Source(dataset_paths.live_dir(DATASET))
        return [v3_surgery.episode_identity(source, e) for e in range(len(source.episodes))]

    steps = []
    for _ in range(2):
        before = episodes()
        editor.delete_episodes_v3(str(DATASET), [0])
        edited = episodes()
        session = lesson(record_rule='grid')
        session.run_for(30)
        after = episodes()
        steps.append({'edited': edited == before[1:], 'kept': after[:len(edited)] == edited, 'new': len(after) - len(edited),
                      'warnings': session.warnings, 'in': dataset_paths.live_dir(DATASET).name,
                      'folder': sorted(os.listdir(DATASET))})
    v3_surgery.integrity(dataset_paths.live_dir(DATASET))
    print(json.dumps({'steps': steps, 'episodes': len(after)}))
    sys.exit(0)

def end():
    os.kill(os.getpid(), 9)                                  # Windows' TerminateProcess

if mode == 'killed':
    session = lesson(n=5)
    session.run_while(lambda: session.dm._record_episode_count < 1 or session.dm._buffer_size() < 10)
    end()
if mode == 'killed in a save':
    from lerobot.datasets import dataset_metadata
    session, write = lesson(n=5), dataset_metadata.write_info
    # its rows and its videos are there, and no file counts it
    dataset_metadata.write_info = lambda *a, **k: end() if session.dm._record_episode_count == 1 else write(*a, **k)
    session.run_for(30)
if mode == 'dies':
    smoke.LeRobotDatasetWrapper.reopen = lambda self: os._exit(9)

session, held = lesson(n=3, record_rule='grid') if mode == 'held' else lesson(record_rule='grid'), {}
if mode == 'held':
    import base64, subprocess
    marker = dataset_sync.session_marker_path(DATASET)
    what, take = {'info.json': (dataset_paths.live_dir(DATASET) / 'meta' / 'info.json', 1), 'the marker': (marker, 1),
                  'the marker at the end': (marker, 2)}[sys.argv[3]]
    session.run_while(lambda: session.dm._record_episode_count < take or session.dm._buffer_size() < 25)
    opens = 'f = open(sys.argv[1])'
    if sys.platform == 'win32':                              # it reads, and shares what the number says
        opens = f'import _winapi; _winapi.CreateFile(sys.argv[1], 0x80000000, {int(sys.argv[4])}, 0, 3, 0, 0)'
    program = subprocess.Popen([sys.executable, '-I', '-c', f'import sys, time; {opens}; print(); sys.stdout.flush(); '
                                'time.sleep(2)', str(what)], stdout=subprocess.PIPE)
    program.stdout.readline()
    if take == 1:
        # the second take is saved, noted and followed by a third
        session.run_while(lambda: session.dm._record_episode_count < 2 or session.dm._buffer_size() < 1)
        note = json.loads(marker.read_text('utf-8'))['holds']
        held['noted'] = json.loads(base64.b64decode(note['small']['info.json']))['total_episodes']
    else:
        session.run_while(lambda: not session.completed)
    held['waited'] = program.poll() is not None
session.run_for(30)
loaded = LeRobotDataset('smoke/omx_f_alt', root=dataset_paths.live_dir(DATASET), video_backend='pyav')
print(json.dumps({'completed': session.completed, 'saved': session.dm._record_episode_count, 'warnings': session.warnings,
                  'episodes': loaded.num_episodes, 'frames': loaded.num_frames, 'wrong': not_as_shown(loaded, session.fed), **held}))
"""


@pytest.fixture
def dataset(student):
    return Path(shutil.copytree(FLEET, student.datasets / "smoke" / NAME))


def _child(mode, student, layout, *given):
    return _run(spawn.python_argv("-c", CHILD, RECORD_SMOKE_SCRIPT, mode, *given, *filter(None, [layout])),
                student.datasets, student.smoke, BOUND_S)[0]


def _report(mode, student, layout, *given) -> dict:
    """What a child that has to come through says at its end."""
    result = _child(mode, student, layout, *given)
    assert result.returncode == 0, _tails(result.stdout, result.stderr, student.datasets)
    return json.loads(result.stdout.splitlines()[-1])


def _went_on(episodes, frames, warnings=()) -> dict:
    """A lesson of two takes behind what was there."""
    return {"completed": True, "saved": 2, "warnings": list(warnings), "episodes": episodes, "frames": frames, "wrong": []}


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_fleet_dataset_survives_a_death_inside_the_checkpoint_and_keeps_its_quality(dataset, student, layout):
    marker = dataset.with_name(f"{NAME}.session.json")
    died = _child("dies", student, layout)
    assert died.returncode == 9 and marker.is_file(), _tails(died.stdout, died.stderr, student.datasets)
    # The episode the dead session had saved is there and whole.
    assert json.loads((dataset / "meta" / "info.json").read_text(encoding="utf-8"))["total_episodes"] == 3

    assert _report("records", student, layout) == _went_on(5, 25 + 3 * 30)
    assert not marker.exists()
    x264 = _x264_options()
    videos = x264.of_every_video(dataset)
    assert len(videos) == 2 * 4 and all(v == x264.LEROBOT_051 for v in videos.values()), videos


@pytest.mark.stack
def test_a_start_goes_on_beside_leftovers_another_program_holds(dataset, student):
    """On Windows nobody removes a file that a scanner or a player has open without sharing its deletion, as Python's
    own ``open`` does not. Elsewhere the first Start clears them."""
    killed = _child("killed", student, "--generations")
    left = sorted(dataset.glob("tmp*/*_streaming.mp4"))
    assert abs(killed.returncode) == 9 and len(left) == 2, _tails(killed.stdout, killed.stderr, student.datasets)
    holds = [open(path, "rb") for path in left]
    for episodes, held in ((5, sys.platform == "win32"), (7, False)):
        assert _report("records", student, "--generations") == _went_on(episodes, 25 + (episodes - 2) * 30)
        assert [path.exists() for path in left] == [held] * 2
        for program in holds:
            program.close()
    assert not dataset.with_name(f"{NAME}.session.json").exists()


@pytest.mark.stack
@IN_BOTH_LAYOUTS
@pytest.mark.parametrize("noted", [True, False], ids=["with its note", "of a release without one"])
def test_a_kill_inside_a_save_costs_that_take_alone(dataset, student, layout, noted):
    """The one moment in which half a take is on the disk. Its rows and videos are, and nothing counts it."""
    marker = dataset.with_name(f"{NAME}.session.json")
    killed = _child("killed in a save", student, layout)
    videos = sorted(path.name for path in dataset.glob("videos/*/*/*.mp4"))
    assert abs(killed.returncode) == 9 and marker.is_file() and len(videos) == 2 * 3, _tails(
        killed.stdout, killed.stderr, student.datasets)
    lost = []
    if noted:
        lost = ["[WARNUNG] Eine Aufnahme wurde mitten im Speichern unterbrochen: In alt fehlt deshalb die letzte Episode, "
                "sonst keine."]
    else:
        old = json.loads(marker.read_text("utf-8"))
        assert old.pop("holds")
        marker.write_text(json.dumps(old), "utf-8")
        refused = _report("unreadable", student, layout)
        assert refused["started"] is False and refused["sentence"].startswith(
            "Die letzte Aufnahme von „alt“ wurde unterbrochen"), refused
        assert marker.is_file(), "nobody has looked at it yet"
        repaired = _report("repaired", student, layout)
        assert (repaired["intact"], repaired["kept"], repaired["left_out"]) == (False, 3, [4]), repaired
    assert _report("records", student, layout) == _went_on(5, 25 + 3 * 30, lost)
    assert not marker.exists()


@pytest.mark.stack
@IN_BOTH_LAYOUTS
@pytest.mark.parametrize("what, shares, waits", [
    pytest.param("info.json", READING, True, id="info.json, and lets nobody write"),
    pytest.param("the marker", READING | WRITING, True, id="the marker, as Python's open does"),
    pytest.param("the marker at the end", READING | WRITING, True, id="the marker at the end, as Python's open does"),
    *(pytest.param(what, READING | WRITING | REMOVAL, False, id=f"{what}, as a scanner does", marks=pytest.mark.skipif(
        sys.platform != "win32", reason="how Windows shares a file")) for what in ("the marker", "the marker at the end"))])
def test_a_file_another_program_holds_for_a_moment_costs_the_lesson_nothing(dataset, student, layout, what, shares, waits):
    """On Windows a program that has a file open says what others may do meanwhile. The recorder waits exactly for one that does
    not share what it needs: LeRobot writes ``info.json`` in place, the marker is replaced, and removed at the end. The page
    sees nothing of it, the next take is noted as ever, and the finished lesson carries no crash marker."""
    report = _report("held", student, layout, what, str(shares))
    assert report.pop("waited") is (waits and sys.platform == "win32"), "it waited for nothing, or not at all"
    assert report.pop("noted", 4) == 4
    assert report == _went_on(5, 25 + 3 * 30) | {"saved": 3}
    assert not dataset.with_name(f"{NAME}.session.json").exists()


def _refusal(mode, dataset, student, layout) -> dict:
    """The child's report of a Start that must refuse ``dataset``, no byte of which it may change."""
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()}
    report = _report(mode, student, layout)
    after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in dataset.rglob("*") if p.is_file()}
    if layout:
        after.pop(dataset / "current")                  # a dataset that came without its pointer has one now
    assert after == before
    return report


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_codec_the_recorder_cannot_write_is_refused_without_a_call_into_lerobot(dataset, student, layout):
    info = dataset / "meta" / "info.json"
    info.write_text(info.read_text(encoding="utf-8").replace('"h264"', '"vp9"'), encoding="utf-8")
    assert _refusal("refused", dataset, student, layout) == {
        "started": False, "calls": [],
        "sentence": "Der Datensatz „alt“ wurde in einem Videoformat aufgenommen, das dieser Roboter nicht aufnimmt. "
                    "Wähle einen neuen Aufgabennamen."}


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_a_dataset_whose_data_no_longer_loads_is_never_recorded_into(dataset, student, layout):
    data = dataset / "data" / "chunk-000" / "file-000.parquet"
    data.write_bytes(data.read_bytes()[:-200])          # its footer is gone; the metadata is whole
    report = _refusal("unreadable", dataset, student, layout)
    assert report["started"] is False and report["sentence"].startswith("Der Datensatz „alt“ auf dem Roboter ist "
                                                                        "beschädigt"), report


@pytest.mark.stack
def test_a_dataset_in_generations_is_edited_and_recorded_on_and_loses_nothing(dataset, student):
    """The Start of an edited dataset once found no ``meta/`` in its folder and removed every recording of it."""
    (dataset / "meta" / "edubotics_record_rule.json").write_text('{"v":1,"record_rule":"grid"}', encoding="utf-8")
    report = _report("edited", student, "--generations")
    whole = {"edited": True, "kept": True, "new": 2, "warnings": []}
    names = [step["in"] for step in report["steps"]]
    assert report == {"episodes": 4, "steps": [
        {**whole, "in": name, "folder": ["current", name]} for name in names]}, report
    assert len(set(names)) == 2 and all(name.startswith("gen-") for name in names), "each edit makes a content of its own"
    assert (dataset.with_name(f"{NAME}.sync.json")).is_file() and not dataset.with_name(f"{NAME}.session.json").exists()


@pytest.mark.stack
@IN_BOTH_LAYOUTS
def test_the_towers_two_windows_never_meet_in_a_dataset_whatever_happened_to_it(dataset, student, layout):
    refused = [False, True, True]           # not started, in its own words, nothing changed
    assert _report("framing", student, layout) == {
        "said": {when: refused for when in ("as it came", "recorded on", "edited", "repaired")},
        "kept": 3, "takes": 3, "stamp": True}
