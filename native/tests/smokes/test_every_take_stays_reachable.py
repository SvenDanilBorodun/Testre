# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Never lock what cannot be unlocked, never remove before it is known that it helps (2026-12-23).

One property and no list of cases: whatever happened to a dataset, and whichever way it was found, the page offers
afterwards at least one action that leaves the student every take that can be proven whole, a sentence that names
„Reparieren“ is only said where that button is and works, every take that goes is named, and no take comes back that never
was: rows of one with the pictures of another. Thirteen kinds of damage; five more in a lesson of a release that kept a whole
lesson in one file of each kind (here every take had files of its own before, so nothing could be exchanged, and a number of
pictures passed for a proof); and three datasets that hold none of the lesson's takes. In the dataset's folder as the images
store it and as Windows does; the ways are the recorder's own Start and lesson, the gate of both uploads, an edit, the judgement at boot, and a kill in the
middle of a take. The recorder, LeRobot, the Daten service and its edit worker are the real ones. LeRobot 0.5.1: ``native/tests/fence/test_every_take_on_lerobot051.py``. ``stack``.

What the page offers for a state is ``ACTIONS`` here and ``cardModel.js`` there (``model.test.js`` holds it to the same).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_proc import spawn  # noqa: E402

sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

BOUND_S = 900      # measured 25 s a layout on a workstation (Apple M5 Pro), 58 s under load

CHILD = r"""
import hashlib, importlib.util, json, logging, os, shutil, sys, types
from pathlib import Path
spec = importlib.util.spec_from_file_location('record_fsm_smoke', sys.argv[1])
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
smoke.PERIOD_S = 0.004                      # a take is as long as its frames; nothing here needs their real time
import av
import pyarrow as pa
import pyarrow.parquet as pq
from physical_ai_server.daten import library, node_service
from physical_ai_server.data_processing import data_editor_v3, dataset_paths, dataset_sync, edit_worker, hub_sync, save_journal
from physical_ai_server.data_processing import v3_surgery as V
logging.disable(logging.CRITICAL)
TAKES, NAME = 3, 'x'
ACTIONS = {'ok': {'delete episodes'}, 'in_session': {'repair'}, 'incomplete': {'repair'}}


def files(root, part):
    return sorted((root / part).rglob('file-*'))

def cut(path, share=None):
    data = path.read_bytes()
    path.write_bytes(data[:20] if share is None else data[:int(len(data) * share)])

def two_frames_short(root):                 # a take of a release that dropped frames in silence
    path = files(root, 'videos/observation.images.scene')[0]
    short = path.with_name('short.mp4')
    with av.open(str(path)) as old, av.open(str(short), 'w') as new:
        stream = old.streams.video[0]
        out = new.add_stream_from_template(template=stream, opaque=True)
        out.time_base = stream.time_base
        for packet in [p for p in old.demux(stream) if p.dts is not None][:-2]:
            packet.stream = out
            new.mux(packet)
    os.replace(short, path)

def one_number_twice(root):                 # a save that failed before info.json, and the next lesson got its number too
    for path in (files(root, 'data')[last], files(root, 'meta/episodes')[last]):
        rows = pq.read_table(path)
        at = rows.schema.get_field_index('episode_index')
        pq.write_table(rows.set_column(at, 'episode_index', pa.array([1] * rows.num_rows, rows.schema.field(at).type)), path)
    change_info(root, total_episodes=TAKES - 1)

def change_info(root, **values):
    path = root / 'meta/info.json'
    path.write_text(json.dumps({**json.loads(path.read_text('utf-8')), **values}), encoding='utf-8')

def torn_tables(*which):
    return lambda root: [cut(files(root, 'meta/episodes')[n]) for n in which]

def its_second_video_gone(root):
    torn_tables(0)(root)
    files(root, 'videos/observation.images.scene')[1].unlink()

last = -1
# {damage: (what it does, the takes it costs)}. A take's table row alone is none: its own files say all that was in it.
DAMAGE = {
    'an old video two frames short': (two_frames_short, {0}),
    'the newest rows without their footer': (lambda r: cut(files(r, 'data')[last]), {TAKES - 1}),
    'the newest rows gone': (lambda r: files(r, 'data')[last].unlink(), {TAKES - 1}),
    'the newest video empty': (lambda r: cut(files(r, 'videos/observation.images.scene')[last], 0), {TAKES - 1}),
    'the newest video cut in half': (lambda r: cut(files(r, 'videos/observation.images.scene')[last], 0.5), {TAKES - 1}),
    'the newest video gone': (lambda r: files(r, 'videos/observation.images.scene')[last].unlink(), {TAKES - 1}),
    'the newest episode table without its footer': (lambda r: cut(files(r, 'meta/episodes')[last]), set()),
    'the middle episode table empty': (lambda r: cut(files(r, 'meta/episodes')[1], 0), set()),
    'the newest episode table and info.json empty': (
        lambda r: (cut(files(r, 'meta/episodes')[last], 0), cut(r / 'meta/info.json', 0)), set()),
    'one number twice': (one_number_twice, set()),
    'stats.json empty': (lambda r: cut(r / 'meta/stats.json', 0), set()),
    'info.json empty': (lambda r: cut(r / 'meta/info.json', 0), set()),
    'tasks.parquet empty': (lambda r: cut(r / 'meta/tasks.parquet', 0), set()),
}

# A lesson of 2.41.9: four takes in one file of rows, the first with twelve pictures too few and the last twelve long, so the
# pictures are as many as the first three takes have rows. Then a lesson of one take. FULL: with videos that were full before
# the third take.
OLD_LESSON = {
    'an old lesson whose first take lost pictures': (lambda r: None, {0}),
    'and its table torn': (torn_tables(0), {0}),
}
FULL = {
    'and its videos were full': (torn_tables(0), {0}),
    'and the next lesson\'s table torn as well': (torn_tables(0, 1), {0}),
    'and one of its second videos gone': (its_second_video_gone, {0, 2, 3}),
}


def without_any_take(at):                   # „Beenden“ in the warm-up
    shutil.rmtree(at.base)
    assert start(at)
    return []

def of_the_old_format(at):
    change_info(at.root, codebase_version='v2.1')
    return []

def killed_in_the_first_save(at):
    first_save = [(p.relative_to(at.root), p.read_bytes()) for part in ('data', 'videos') for p in files(at.root, part)[:1]]
    without_any_take(at)
    marker = {'repo_id': at.id, 'episodes_saved': 0, 'holds': json.loads(save_journal.SaveJournal(at.root).note())}
    for path, content in first_save:
        (at.root / path).parent.mkdir(parents=True, exist_ok=True)
        (at.root / path).write_bytes(content)
    dataset_sync.session_marker_path(at.dataset).write_text(json.dumps(marker), encoding='utf-8')
    return original[:1]

# What the student knows of (his takes in their order), and nothing of it can be proven whole.
WITHOUT_ONE = {'a dataset without any take': without_any_take, 'a dataset of the old format': of_the_old_format,
               'killed in the first save': killed_in_the_first_save}


class At:
    # one case: a copy of the lesson, the Daten service on it, and what the page would show
    def __init__(self, base):
        self.base = base
        self.said = []
        self.deleted = None
        self.recorded = []                  # by a lesson since
        self.left_out = []
        self.service = node_service.DatenService(
            types.SimpleNamespace(data_manager=None, on_recording=False, robot_type='omx_f'), root=base, ros=False,
            start_threads=False, secret=b'x' * 32, spawn=lambda f, *a: f(*a), disk_free=lambda path: 10 ** 12,
            token_reader=lambda: '')
        self.service.run_edit_process = lambda payload, job_id=None: edit_worker.run_edit(payload, root=base)

    @property
    def dataset(self):
        return next(p for p in self.base.rglob(f'omx_f_{NAME}') if p.is_dir())

    @property
    def id(self):
        return dataset_sync.folder_id(self.dataset)

    @property
    def root(self):
        return dataset_paths.live_dir(self.dataset)

    def command(self, action, **args):
        out = self.service.command(action, json.dumps(
            {'dataset': self.id, 'meta_digest': dataset_sync.meta_digest(self.root), **args}))
        if not out['success']:
            self.said.append(out['message'])
            return False
        job = next((j for j in self.service.state_payload()['jobs'] if j['job_id'] == out['result'].get('job_id')), {})
        self.said.append(job.get('message') or '')
        self.left_out = job.get('left_out') or []
        return job.get('state') != 'failed'

    def offered(self):
        entry = library.Library(self.base).entry(self.id)
        return ACTIONS.get(entry['state'], set()) | ({'repair'} if entry.get('damaged') else set())

    def copy(self):
        there = self.base.with_name(self.base.name + '+')
        shutil.rmtree(there, True)
        shutil.copytree(self.base, there, copy_function=shutil.copy2)
        return At(there)


def session(base, **more):
    return smoke.Session(base, NAME, warmup=0, episode=1, reset=0, **more)

def identities(src):
    return [V.episode_identity(src, e) for e in range(len(src.episodes))]

def record_an_old_lesson(base, full):
    from lerobot.datasets import dataset_metadata, dataset_writer, video_utils
    encoder, writer, meta, dm = (video_utils.StreamingVideoEncoder, dataset_writer.DatasetWriter,
                                 dataset_metadata.LeRobotDatasetMetadata, smoke.DataManager)
    was = (encoder.feed_frame, writer._save_episode_video, meta.video_files_size_in_mb, dm._checkpoint_dataset,
           smoke.dm_module.EARLY_SAVE_MIN_S)
    fed, limit = {}, [200]

    def feed(self, key, image):
        fed[key] = fed.get(key, 0) + 1
        if not 5 <= fed[key] < 5 + 12:      # LeRobot's encoder drops a picture when its queue is full
            was[0](self, key, image)

    def save(self, key, episode, temp_path=None):
        limit[0] = 0 if full and episode == 2 else 200
        return was[1](self, key, episode, temp_path=temp_path)
    encoder.feed_frame, writer._save_episode_video, meta.video_files_size_in_mb = feed, save, property(lambda self: limit[0])
    dm._checkpoint_dataset, smoke.dm_module.EARLY_SAVE_MIN_S = lambda self: False, 0.0
    try:
        old = session(base, n=4)
        old.run_while(lambda: old.dm._record_episode_count < 3 or old.dm._buffer_size() < 12, 60)
        old.dm.record_early_save()
        old.run_while(lambda: True, 60)
    finally:
        (encoder.feed_frame, writer._save_episode_video, meta.video_files_size_in_mb, dm._checkpoint_dataset,
         smoke.dm_module.EARLY_SAVE_MIN_S) = was
    new = session(base, n=1)
    new.i = 500
    new.run_while(lambda: True)
    assert old.completed and new.completed
    root = At(base).root
    assert [len(files(root, part)) for part in ('data', 'meta/episodes', 'videos/observation.images.scene')] == [2, 2, 2 + full]
    src = V.Source(root)
    assert [row['length'] for row in src.episodes] == [30, 30, 30, 12, 30]
    return ['the hurt one'] + [V.episode_identity(src, e) for e in range(1, 5)]

def start(at, n=1):
    at.base.mkdir(parents=True, exist_ok=True)
    dm = smoke.DataManager(at.base, 'omx_f', smoke.task(NAME, warmup=0, episode=1, reset=0, n=n), upload_callback=None)
    opened = dm.check_lerobot_dataset(smoke.frame(0), smoke.JOINTS)
    at.said.append(dm._last_warning_message)
    return opened

def gate(at):
    if at.command('upload'):                # the service's own refusal, before the worker takes it
        raise AssertionError('no worker takes an upload here')
    if library.dataset_state(at.dataset) == 'ok':
        try:
            hub_sync.local_gate(at.dataset, {})
        except hub_sync.Refused as e:
            at.said.append(smoke.DataManager._UPLOAD_REFUSALS_DE[e.code])

def lesson_and_upload(at):
    if start(at):
        lesson = session(at.base, n=1)
        lesson.i = 1000                     # its take is not the first one again
        lesson.run_while(lambda: True)
        assert lesson.completed
        src = V.Source(at.root)
        at.recorded = [V.episode_identity(src, len(src.episodes) - 1)]
    gate(at)

def edit(at):
    middle = identities(V.Source(at.root))[1] if library.dataset_state(at.dataset) == 'ok' and healthy(at) else None
    if at.command('edit', op='delete', episodes=[1]):
        at.deleted = middle                 # as the student asked

def healthy(at):
    src = V.Source(at.root)
    return all(provable(src, e) for e in range(len(src.episodes)))

def dead_session(at, note):
    if dataset_sync.session_marker_path(at.dataset).exists():
        at.service._judge_interrupted(at.dataset)
        return
    root = at.root
    marker = {'repo_id': at.id, 'episodes_saved': 1}
    if note:
        marker['holds'] = json.loads(save_journal.SaveJournal(root).note())
    stray = root / 'tmpab12cd_9'            # the take that was running
    stray.mkdir()
    (stray / 'observation.images.scene_streaming.mp4').write_bytes(b'0' * 64)
    dataset_sync.session_marker_path(at.dataset).write_text(json.dumps(marker), encoding='utf-8')
    at.service._judge_interrupted(at.dataset)

WAYS = {
    'the upload after a lesson': lesson_and_upload,
    'an upload': gate,
    'an edit': edit,
    'a Start': start,
    'a boot after a session of an older release': lambda at: dead_session(at, note=False),
    'a boot after a kill in a take': lambda at: dead_session(at, note=True),
    'only a look at the card': lambda at: None,
}
UNJUDGED = 'a boot after a kill in a take', 'only a look at the card'      # the note knows the dataset is as the session found it


def fingerprint(at):
    out = hashlib.sha256()
    for path in sorted(p for p in at.base.rglob('*') if p.is_file() and not p.name.endswith('.lock')):
        out.update(path.relative_to(at.base).as_posix().encode() + b'\0' + path.read_bytes() + b'\0')
    return out.hexdigest()

KNOWN = {}

def best_action(at, takes):
    # {action the page offers: how many of ``takes`` the student has after it, else why the dataset is then not whole}, and
    # the numbers of the takes that „Reparieren“ said are gone
    key = fingerprint(at)
    if key not in KNOWN:
        out = {}
        for action in sorted(at.offered()) + ['none']:
            then = at.copy()
            if action == 'repair':
                then.command('repair')
            elif action == 'delete episodes':       # those the student sees are not playable, or that have no rows
                src = V.Source(then.root)
                bad = [e for e in range(len(src.episodes)) if not provable(src, e)]
                if bad:
                    then.command('edit', op='delete', episodes=bad)
            try:
                if library.dataset_state(then.dataset) == 'empty':
                    out[action] = [], then.left_out
                    continue
                hub_sync.local_gate(then.dataset, {})
                out[action] = identities(V.Source(then.root)), then.left_out
            except Exception as e:
                out[action] = f'{type(e).__name__}: {e}'[:120] + ' | ' + ' '.join(filter(None, then.said))[:160]
        KNOWN[key] = out
    nobodys = {a: len(set(got[0]) - {*takes['of the student'], *at.recorded}) for a, got in KNOWN[key].items() if isinstance(got, tuple)}
    if any(nobodys.values()):
        return {'takes that never were, after': nobodys}, [], ['of nobody']
    kept = {a: len(set(takes['whole']) & set(got[0])) if isinstance(got, tuple) else got for a, got in KNOWN[key].items()}
    if not isinstance(kept.get('repair'), int):
        return kept, [], []
    left, named = KNOWN[key]['repair']
    return kept, [n for n, i in enumerate(takes['of the student'], 1) if i not in left], named

def provable(src, episode):
    try:
        V.episode_identity(src, episode)
        return src.data_rows(episode).num_rows == src.episodes[episode]['length']
    except Exception:
        return False


first = Path(smoke.ROOT) / 'lesson'
lesson = session(first, n=TAKES)
lesson.run_while(lambda: True, 60)
original = identities(V.Source(At(first).root))
assert lesson.completed and len(set(original)) == TAKES
lessons = [(DAMAGE, first, original)]
for damages, name in ((OLD_LESSON, 'old lesson'), (FULL, 'old and full')):
    lessons.append((damages, first.with_name(name), record_an_old_lesson(first.with_name(name), damages is FULL)))
wrong, cases = [], 0
for damage in [*DAMAGE, *OLD_LESSON, *FULL, *WITHOUT_ONE]:
    for way, find in WAYS.items():
        if damage == 'a dataset of the old format' and way.startswith('a boot'):
            continue                        # nothing of ours records into one
        cases += 1
        at = At(Path(smoke.ROOT) / 'case')
        shutil.rmtree(at.base, True)
        damages, lesson, known = next((of for of in lessons if damage in of[0]), lessons[0])
        shutil.copytree(lesson, at.base, copy_function=shutil.copy2)
        if damage in damages:
            harm, costs = damages[damage]
            harm(at.root)
            takes = [i for n, i in enumerate(known) if n not in costs]
        else:
            known, takes = WITHOUT_ONE[damage](at), []
        try:
            find(at)
        except Exception as e:
            wrong.append([damage, way, f'raised {type(e).__name__}: {e}'[:200]])
            continue
        if way in UNJUDGED and library.dataset_state(at.dataset) == 'ok':
            continue                        # nobody has found it, and it locks nothing: the next upload or Start does
        takes = [i for i in takes if i != at.deleted]
        kept, gone, named = best_action(at, {'whole': takes, 'of the student': [i for i in known if i != at.deleted]})
        if gone != named:
            wrong.append([damage, way, 'gone and not named, or named and not gone', gone, named])
        if way == 'a Start' and damage == 'killed in the first save' and not any('fehlt deshalb' in s for s in at.said):
            wrong.append([damage, way, 'the Start took the episode back and says nothing', at.said])
        if takes and not any(got == len(takes) for got in kept.values()):
            wrong.append([damage, way, 'no action leaves every whole take', kept])
        if any('Reparieren' in s for s in at.said) and kept.get('repair') != len(takes):
            wrong.append([damage, way, 'a sentence sends the student to „Reparieren“', [s for s in at.said if s], kept])
print('SAID ' + json.dumps({'cases': cases, 'wrong': wrong}, ensure_ascii=False))
"""


def run_child(python, tmp_path, layout="", env=()):
    """The property on the LeRobot of ``python`` (its command line up to the script's argument), or the list of what is wrong."""
    script = reference_paths.abspath(reference_paths.RECORD_FSM_SMOKE)
    result = subprocess.run(
        [*python, "-c", CHILD, script, *filter(None, [layout])], stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=BOUND_S,
        env=dict(os.environ, HF_HUB_OFFLINE="1", HF_HOME=str(tmp_path / "hf"), EDUBOTICS_SMOKE_RUNTIME="native",
                 EDUBOTICS_SMOKE_ROOT=str(tmp_path / "datasets"), PYTHONUTF8="1", **dict(env)))
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
    said = json.loads(next(line for line in result.stdout.splitlines() if line.startswith("SAID ")).removeprefix("SAID "))
    assert said["cases"] == 13 * 7 + 5 * 7 + 7 + 5 + 7
    return said["wrong"]


@pytest.mark.stack
@pytest.mark.parametrize("layout", ["", "--generations"], ids=["today", "generations"])
def test_the_page_offers_an_action_that_leaves_every_whole_take(tmp_path, layout):
    wrong = run_child(spawn.python_argv(), tmp_path, layout)
    assert wrong == [], "\n".join(json.dumps(w, ensure_ascii=False) for w in wrong)
