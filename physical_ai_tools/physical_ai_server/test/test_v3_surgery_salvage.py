"""F1 (2026-12-11, review D-1, owner OD-B1 c): what Daten's „Reparieren“ rebuilds.

A hard end (power cut, ``wsl --shutdown``, an OOM kill) in a recording session
from before the per-episode checkpoint left ``info.json`` counting episodes
whose data and episode parquet files never got their footer. ``salvage`` is every
take that proves whole, one by one, old or new, and names the numbers of the
others. What says something about all of them (the task table, ``info.json``) is
made again from them; a layout the engine refuses, a symlink out of the dataset
and nothing whole at all are refused ``broken``. The rebuild itself is the engine's
lossless ``assemble`` + ``verify`` (``data_editor_v3.repair_dataset_v3``),
proven with the real LeRobot writer and a real hard kill in the server image.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import textwrap

import pytest

av = pytest.importorskip('av')
pa = pytest.importorskip('pyarrow')
pq = pytest.importorskip('pyarrow.parquet')
np = pytest.importorskip('numpy')

from physical_ai_server.daten import texts_de  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from test_v3_cut_episode import _unaligned  # noqa: E402
from test_v3_surgery_layout import build_dataset, build_real_dataset, tree_digest  # noqa: E402

HAS_LEROBOT = importlib.util.find_spec('lerobot') is not None
needs_lerobot = pytest.mark.skipif(not HAS_LEROBOT, reason='LeRobot only in the server image')
EPISODES = Path('meta') / 'episodes' / 'chunk-000'


@pytest.mark.parametrize('trouble', [OSError(24, 'Too many open files'), OSError(5, 'Input/output error'),
                                     PermissionError(13, 'Permission denied'), OSError(12, 'Cannot allocate memory'), MemoryError()],
                         ids=lambda e: type(e).__name__ + str(getattr(e, 'errno', '') or ''))
def test_what_the_pc_cannot_do_costs_no_episode(tmp_path, monkeypatch, trouble):
    """„Reparieren“ took a table file it could not read for once for a damaged one, and its episodes were gone."""
    dataset = tmp_path / 'lena' / 'omx_f_a'
    root = build_dataset(dataset, lengths=(20, 21))
    _split_episode_file(root, 1)
    real = pq.read_table

    def read(path, *a, **k):
        if Path(path).name == 'file-001.parquet':
            raise trouble
        return real(path, *a, **k)
    monkeypatch.setattr(pq, 'read_table', read)
    with pytest.raises(type(trouble)):
        V.salvage(root)
    S.session_marker_path(dataset).write_text('{}', encoding='utf-8')
    said = edit_worker.run_edit({'mode': 'repair', 'dataset_path': str(dataset)}, root=tmp_path)
    held = P.platform_compat.is_busy(trouble)                           # with generations 13 is another program's file
    assert (said['success'], said['message']) == (
        False, texts_de.DATASET_FILE_BUSY_DE if held else texts_de.NOT_NOW_DE)
    monkeypatch.undo()
    assert len(V.salvage(root).episodes) == 2


def _crashed_second_session(root, *, extra_episodes=2, extra_frames=40):
    """What LeRobot 0.5.1 left after a hard end in a resumed session (review E1):
    a data file without its footer, an episodes file never closed, info.json
    already counting the lost episodes."""
    data = root / 'data' / 'chunk-000' / 'file-001.parquet'
    pq.write_table(pq.read_table(root / 'data' / 'chunk-000' / 'file-000.parquet'), data)
    data.write_bytes(data.read_bytes()[:-200])
    (root / EPISODES / 'file-001.parquet').write_bytes(b'PAR1' + b'\x00' * 64)
    p = root / 'meta' / 'info.json'
    info = json.loads(p.read_text(encoding='utf-8'))
    info['total_episodes'] += extra_episodes
    info['total_frames'] += extra_frames
    p.write_text(json.dumps(info), encoding='utf-8')


def _split_episode_file(root, first_rows):
    """The episode table in two files: rows [0, first_rows) and the rest."""
    f = root / EPISODES / 'file-000.parquet'
    t = pq.read_table(f)
    pq.write_table(t.slice(0, first_rows), f)
    pq.write_table(t.slice(first_rows), root / EPISODES / 'file-001.parquet')


def test_the_readable_prefix_is_kept_and_the_unreadable_files_are_named(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_crash', lengths=(20, 21, 22))
    _crashed_second_session(root)
    with pytest.raises(V.SurgeryError):
        V.integrity(root)
    src = V.salvage(root)
    assert [r['episode_index'] for r in src.episodes] == [0, 1, 2]
    assert src.skipped == [(EPISODES / 'file-001.parquet').as_posix()]
    assert [src.data_rows(e).num_rows for e in range(3)] == [20, 21, 22]


def test_an_intact_dataset_is_its_own_salvage(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_ok')
    src = V.salvage(root)
    assert len(src.episodes) == 3 and src.skipped == []


def test_without_salvage_an_unreadable_episode_file_still_refuses(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_strict')
    _crashed_second_session(root)
    with pytest.raises(V.SurgeryError) as e:
        V.Source(root)
    assert e.value.code == 'layout'


def test_nothing_readable_is_refused(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_none')
    for path in (root / EPISODES / 'file-000.parquet', root / 'data' / 'chunk-000' / 'file-000.parquet'):
        path.write_bytes(b'PAR1' + b'\x00' * 64)
    with pytest.raises(V.SurgeryError) as e:
        V.salvage(root)
    assert e.value.code == 'broken'


def _shorter(root, camera, ep):
    """The last packet of an episode gone from a camera's file: a take of a release that dropped frames in silence."""
    src = V.Source(root)
    path = src.video_file(ep, camera)
    end = src.episodes[ep][f'videos/{camera}/to_timestamp']
    out = path.with_name('short.mp4')
    with av.open(str(path)) as old, av.open(str(out), 'w') as new:
        stream = old.streams.video[0]
        copy = new.add_stream_from_template(template=stream, opaque=True)
        copy.time_base = stream.time_base
        for packet in old.demux(stream):
            if packet.dts is not None and packet.pts != round(end / stream.time_base) - round(1 / 30 / stream.time_base):
                packet.stream = copy
                new.mux(packet)
    os.replace(out, path)


def _rows(root, change):
    f = root / 'data' / 'chunk-000' / 'file-000.parquet'
    pq.write_table(change(pq.read_table(f)), f)


def _split_rows(root, first_rows, change):
    """The data in two files, the last episode's rows (``change``d) in the second."""
    f = root / 'data' / 'chunk-000' / 'file-000.parquet'
    rows, table = pq.read_table(f), root / EPISODES / 'file-000.parquet'
    pq.write_table(rows.slice(0, first_rows), f)
    pq.write_table(change(rows.slice(first_rows)), f.with_name('file-001.parquet'))
    episodes = pq.read_table(table).to_pylist()
    episodes[2]['data/file_index'] = 1
    pq.write_table(pa.Table.from_pylist(episodes), table)


@pytest.mark.parametrize('harm, left_out', [
    (lambda root: (_split_episode_file(root, 1), (root / EPISODES / 'file-000.parquet').write_bytes(b'PAR1' + b'\0' * 64)), [0]),
    (lambda root: _shorter(root, 'observation.images.scene', 1), [1]),
    (lambda root: _rows(root, lambda t: t.slice(0, t.num_rows - 1)), [2]),
    (lambda root: _rows(root, lambda t: t.filter(pa.compute.not_equal(t['episode_index'], 0))), [0]),
    (lambda root: _rows(root, lambda t: t.take([1, 0, *range(2, t.num_rows)])), [0]),
    (lambda root: _split_rows(root, 41, lambda t: t.set_column(
        t.schema.get_field_index('action'), 'action', pa.array(['x'] * t.num_rows))), [2]),
], ids=['an old table file', 'a video one frame short', 'a row short', 'no rows', 'rows out of order', 'no numbers'])
def test_what_is_not_whole_is_left_out_and_named_and_the_rest_is_kept(tmp_path, harm, left_out):
    """One bad take cost the whole dataset, however old it was."""
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a')
    before = V.Source(root)
    identities = [V.episode_identity(before, e) for e in range(3)]
    harm(root)
    src = V.salvage(root)
    assert src.left_out == left_out
    assert [V.episode_identity(src, e) for e in range(len(src.episodes))] == [
        i for n, i in enumerate(identities) if n not in left_out]


@pytest.mark.parametrize('wrong', [None, 0, 1], ids=['equal', 'the first is wrong', 'the second is wrong'])
def test_a_row_that_was_written_twice_counts_once(tmp_path, wrong):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a')
    rows = pq.read_table(root / EPISODES / 'file-000.parquet').to_pylist()
    for n, part in enumerate((rows, rows[2:])):
        part = [{**row, 'length': row['length'] + (n == wrong and row['episode_index'] == 2)} for row in part]
        pq.write_table(pa.Table.from_pylist(part), root / EPISODES / f'file-00{n}.parquet')
    src = V.salvage(root)
    assert [r['episode_index'] for r in src.episodes] == [0, 1, 2] and src.left_out == []



@pytest.mark.parametrize('hurt, left_out', [(False, []), (True, [1])])
def test_two_takes_with_one_number_are_two_takes(tmp_path, hurt, left_out):
    """An old release's save failed between the table and info.json, and the next lesson's first take got its number too:
    one of the two was gone after „Reparieren“, without a word (2026-12-24)."""
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a')
    before = V.Source(root)
    identities = [V.episode_identity(before, e) for e in range(3)]
    _split_rows(root, 41, lambda t: t.slice(int(hurt)).set_column(
        t.schema.get_field_index('episode_index'), 'episode_index', pa.array([1] * (t.num_rows - hurt))))
    table = root / EPISODES / 'file-000.parquet'
    rows = pq.read_table(table).to_pylist()
    rows[2]['episode_index'] = 1
    pq.write_table(pa.Table.from_pylist(rows), table)
    info = V.read_info(root)
    (root / 'meta' / 'info.json').write_text(json.dumps({**info, 'total_episodes': 2}), encoding='utf-8')
    src = V.salvage(root)
    assert [V.episode_identity(src, e) for e in range(len(src.episodes))] == identities[:3 - hurt]
    assert src.left_out == left_out

def test_takes_that_are_whole_and_cannot_be_cut_are_never_dropped(tmp_path):
    """A dataset of somebody else's recorder, its episodes not on keyframes: nothing is damaged, and there is no lossless copy."""
    root = _unaligned(build_dataset(tmp_path / 'lena' / 'omx_f_a'))
    with pytest.raises(V.SurgeryError) as e:
        V.salvage(root)
    assert e.value.code == 'unaligned'


def test_a_torn_task_table_is_read_off_the_takes(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a', tasks=['Hebe.', 'Lege.', 'Hebe.'])
    tasks = V.Source(root).task_by_index
    (root / 'meta' / 'tasks.parquet').write_bytes(b'PAR1')
    src = V.salvage(root)
    assert src.task_by_index == tasks and len(src.episodes) == 3
    with pytest.raises(V.SurgeryError):
        V.Source(root)


@needs_lerobot
@pytest.mark.parametrize('name, damaged', [('omx_f_a', False), ('omx_f_a', True), ('downloaded', False)])
def test_a_torn_info_json_is_made_again_from_the_robot_and_the_files(tmp_path, name, damaged):
    """A power cut empties it, and every take is there. Whose joints the columns are only the robot's profile says."""
    root = build_dataset(tmp_path / 'lena' / name)
    info = V.read_info(root)
    if damaged:
        (root / 'data' / 'chunk-000' / 'file-0000.parquet').write_bytes(b'PAR1')         # sorts first, says nothing
    (root / 'meta' / 'info.json').write_bytes(b'')
    if name == 'downloaded':
        with pytest.raises(V.SurgeryError) as e:
            V.salvage(root, name)
        assert e.value.code == 'broken'
        return
    made = V.salvage(root, name).info
    assert (made['fps'], made['robot_type']) == (info['fps'], 'omx_f')
    for key, feature in info['features'].items():
        if key.startswith('observation') or key == 'action':
            assert made['features'][key]['names'] == feature['names'] and list(made['features'][key]['shape']) == list(feature['shape'])



@needs_lerobot
def test_what_the_new_info_json_says_of_the_videos_is_what_the_old_one_said(tmp_path):
    """The encoder's settings too: no video names them, and without them the next lesson was recorded in a poorer quality."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,),))
    info = V.read_info(root)
    (root / 'meta' / 'info.json').write_bytes(b'')
    made = V.salvage(root, 'omx_f_a').info
    for camera in V.video_keys_of(info):
        assert made['features'][camera]['info'] == info['features'][camera]['info']


def test_an_info_json_is_never_made_for_another_robots_rows(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a', joints=7)
    (root / 'meta' / 'info.json').write_bytes(b'')
    with pytest.raises(V.SurgeryError) as e:
        V.salvage(root, 'omx_f_a')
    assert 'is not of omx_f' in str(e.value)


@needs_lerobot
@pytest.mark.parametrize('harm', [lambda videos: shutil.rmtree(videos), lambda videos: next(videos.rglob('*.mp4')).write_bytes(b'')],
                         ids=['no videos', 'no video of one camera'])
def test_an_info_json_is_never_made_without_a_camera(tmp_path, harm):
    """Without any videos it is what a power cut in the first lesson of an old release leaves, and „ein unerwarteter Fehler“
    sent nobody to the deletion. With those of one camera the takes of two would have been whole with one."""
    root = build_dataset(tmp_path / 'lena' / 'omx_f_a')
    (root / 'meta' / 'info.json').write_bytes(b'')
    harm(root / 'videos')
    with pytest.raises(V.SurgeryError) as e:
        V.salvage(root, 'omx_f_a')
    assert e.value.code == 'broken'

def test_a_symlink_out_of_the_dataset_is_refused_never_skipped(tmp_path):
    root = build_dataset(tmp_path / 'lena' / 'omx_f_link')
    outside = tmp_path / 'outside.parquet'
    outside.write_bytes((root / EPISODES / 'file-000.parquet').read_bytes())
    os.symlink(outside, root / EPISODES / 'file-001.parquet')
    with pytest.raises(V.SurgeryError) as e:
        V.salvage(root)
    assert e.value.code == 'broken'


# ── with LeRobot (the server image): a real hard kill, a real rebuild ────────

_HARD_KILLED_SESSION = textwrap.dedent('''
    import os, sys
    import numpy as np
    sys.path.insert(0, {test_dir!r})
    from test_v3_surgery_layout import JOINT_NAMES, _frame
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper
    def frame(ep, f):
        out = {{f'observation.images.{{c}}': _frame(ci, 50 + ep, f, 48, 64, 0)
                for ci, c in enumerate(('gripper', 'scene'))}}
        out['observation.state'] = np.full(6, f, np.float32)
        out['action'] = np.full(6, f + 0.5, np.float32)
        out['task'] = 'Lege den gelben Würfel in die blaue Schale.'
        return out
    ds = LeRobotDatasetWrapper.resume({repo!r}, root={root!r})
    for ep in range({episodes}):
        for f in range({n}):
            ds.add_frame(frame(ep, f))
        ds.save_episode()
    # a third take is running when the process dies: no finalize, no __del__
    for f in range(5):
        ds.add_frame(frame(2, f))
    os.kill(os.getpid(), 9)
''')


def _hard_killed_resumed_session(root, n=10, episodes=2):
    """Two saved episodes leave no episode file at all (LeRobot buffers 10
    rows); twelve leave one whose first ten rows were flushed WITHOUT a footer
    — the file the salvage must skip.

    Killed, as a power cut or the task manager does it (Windows: TerminateProcess).
    ``os._exit`` is Windows' ExitProcess, which still runs every DLL's own end, and beside
    an encoder that is just opening that crashed in 35 of 3,274 (2026-12-28)."""
    repo = f'{root.parent.name}/{root.name}'
    script = _HARD_KILLED_SESSION.format(test_dir=str(Path(__file__).resolve().parent), repo=repo,
                                         root=str(root), n=n, episodes=episodes)
    proc = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=300)
    assert abs(proc.returncode) == 9, proc.stderr[-2000:]


def _repair(root, **kw):
    from physical_ai_server.data_processing import data_editor_v3
    return data_editor_v3.repair_dataset_v3(str(root), **kw)


def _marker(root):
    return S.session_marker_path(root)


@needs_lerobot
@pytest.mark.parametrize('lost', [2, 12])
def test_a_dataset_a_hard_end_broke_is_rebuilt_from_its_readable_episodes(tmp_path, lost):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    dataset = tmp_path / 'lena' / 'omx_f_rebuild'
    root = build_real_dataset(dataset, sessions=((12, 13, 12),))
    first = V.Source(root)
    before = [V.episode_identity(first, e) for e in range(3)]
    _hard_killed_resumed_session(root, episodes=lost)
    _marker(dataset).write_text('{}', encoding='utf-8')
    with pytest.raises(V.SurgeryError):
        V.integrity(root)
    assert [p.name for p in root.iterdir() if p.name.startswith('tmp')], 'the encoder left its temp folder'
    episode_files = sorted((root / EPISODES).glob('*.parquet'))
    assert len(episode_files) == (2 if lost > 10 else 1), 'a footer-less episode file only beyond the buffer'

    result = _repair(dataset)
    assert result == {'intact': False, 'rebuilt': True, 'kept': 3, 'lost': lost, 'left_out': list(range(4, 4 + lost))}
    assert not _marker(dataset).exists()
    root = P.live_dir(dataset)
    src = V.integrity(root)
    assert [V.episode_identity(src, e) for e in range(3)] == before, 'the kept episodes are bit-identical'
    assert LeRobotDataset('lena/omx_f_rebuild', root=root).num_episodes == 3
    assert not [p.name for p in root.iterdir() if p.name.startswith('tmp')]
    assert not list(tmp_path.joinpath('lena').glob('omx_f_rebuild.*_edit'))



def _tear(path, size=20):
    path.write_bytes(path.read_bytes()[:size])


def _file(root, part, n):
    return sorted((root / part).rglob('file-*'))[n]


@needs_lerobot
@pytest.mark.parametrize('sessions, torn, also', [
    (((12,), (13,), (14,)), [2], None),
    (((12,), (13,), (14,)), [0], None),
    (((12,), (13,), (14,)), [1], 'tasks.parquet'),
    (((12,), (13,), (14,)), [1, 2], 'stats.json'),
    (((12,), (13,), (14,)), [0, 1, 2], 'info.json'),
    (((12, 13), (14,), (15,)), [1, 2], None),
    (((12, 13), (14, 15)), [1], None),
    (((12, 13, 14),), [0], 'info.json'),
], ids=['the newest', 'the first', 'the middle one', 'two', 'all, and info.json', 'behind an edited dataset',
        'of a whole session before 2.41.10', 'of all there is'])
def test_a_table_row_that_alone_is_torn_is_made_again(tmp_path, sessions, torn, also):
    """The commonest damage of a full disk: of the newest take only the table row is torn. The take was dropped, and its rows
    and its videos went with the old copy (2026-12-24)."""
    dataset = tmp_path / 'lena' / 'omx_f_a'
    root = build_real_dataset(dataset, sessions=sessions)
    was = V.Source(root)
    identities = [V.episode_identity(was, e) for e in range(len(was.episodes))]
    for n in torn:
        _tear(_file(root, 'meta/episodes', n))
    if also:
        (root / 'meta' / also).write_bytes(b'')
    src = V.salvage(root, dataset.name)
    assert src.left_out == []
    for row, before in zip(src.episodes, was.episodes, strict=True):
        assert set(row) == set(before)
        for column, value in before.items():
            pictures = column.startswith('stats/observation.images') and not column.endswith('/count')
            assert row[column] == value if column == 'tasks' else np.shape(row[column]) == np.shape(value) and np.allclose(
                row[column], value, rtol=0, atol=0.03 if pictures else 1e-6), column
    _marker(dataset).write_text('{}', encoding='utf-8')
    count = len(identities)
    assert _repair(dataset) == {'intact': False, 'rebuilt': True, 'kept': count, 'lost': 0, 'left_out': []}
    after = V.integrity(P.live_dir(dataset))
    assert [V.episode_identity(after, e) for e in range(count)] == identities


@needs_lerobot
def test_the_files_of_a_torn_row_are_the_next_of_each_kind(tmp_path):
    """The numbers of the kinds differ as soon as a video was full before the rows were."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12, 13), (14,)), video_mb=0.001)
    was = V.Source(root).episodes
    assert [(row['data/file_index'], row['videos/observation.images.scene/file_index']) for row in was] == [(0, 0), (0, 1), (1, 2)]
    _tear(_file(root, 'meta/episodes', 1))
    assert [V._known_by(row) for row in V.salvage(root).episodes] == [V._known_by(row) for row in was]


@needs_lerobot
@pytest.mark.parametrize('trouble', [OSError(24, 'Too many open files'), OSError(5, 'Input/output error'), MemoryError()], ids=repr)
def test_what_the_pc_cannot_do_while_a_row_is_made_costs_no_take(tmp_path, monkeypatch, trouble):
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,), (13,)))
    _tear(_file(root, 'meta/episodes', 1))
    real, failed = av.open, []

    def once(*a, **k):
        if not failed:
            failed.append(1)
            raise trouble
        return real(*a, **k)
    monkeypatch.setattr(V.av, 'open', once)
    with pytest.raises(type(trouble)):
        V.salvage(root)
    assert len(V.salvage(root).episodes) == 2


def _another_take_of_that_length(root):
    """Rows of a later save beside the videos of an earlier one: the save that wrote both never got to its table row."""
    _file(root, 'meta/episodes', 2).unlink()


def _one_row_less(root):
    path = _file(root, 'data', 2)
    pq.write_table(pq.read_table(path).slice(0, 13), path)
    _tear(_file(root, 'meta/episodes', 2))


def _the_last_was_never_appended(root, before=25, cameras=('scene',)):
    """A session before the per-episode checkpoint has one file of each kind; its last save got no further than one camera."""
    for camera in cameras:
        video = _file(root, f'videos/observation.images.{camera}', 0)
        V.write_clip(video, 0.0, before / 30, before, video.with_name('shorter.mp4'))
        os.replace(video.with_name('shorter.mp4'), video)
    _tear(_file(root, 'meta/episodes', 0))


def _the_video_ends_inside_a_take(root):
    video = _file(root, 'videos/observation.images.scene', 0)
    V.write_clip(video, 0.0, 24 / 30, 24, video.with_name('shorter.mp4'))
    os.replace(video.with_name('shorter.mp4'), video)
    _tear(_file(root, 'meta/episodes', 0))


def _rows_that_begin_inside_a_take(root):
    """And the last save failed before its pictures: two takes of 12, and the video's first is not the first of the rows."""
    rows = _file(root, 'data', 0)
    pq.write_table(pq.read_table(rows).slice(1), rows)
    _the_last_was_never_appended(root, 12, ('gripper', 'scene'))


def _two_tables_and_a_video_of_the_first(root):
    """A lesson of one take has one file of each kind, whatever became of them, so the next one's are known."""
    _tear(_file(root, 'meta/episodes', 0))
    _tear(_file(root, 'meta/episodes', 1))
    _file(root, 'videos/observation.images.scene', 0).write_bytes(b'')


def _no_text_for_its_task(root):
    _tear(_file(root, 'meta/episodes', 2))
    (root / 'meta' / 'tasks.parquet').write_bytes(b'')


def _the_others_have_no_quantiles(root):
    """Of a LeRobot that counted less: rows of two shapes make no table, and no repair at all."""
    for n in (0, 1):
        table = _file(root, 'meta/episodes', n)
        rows = pq.read_table(table)
        pq.write_table(rows.drop_columns([c for c in rows.column_names if '/q' in c]), table)
    _tear(_file(root, 'meta/episodes', 2))


def _nothing_counts_it(root):
    """One power cut: ``info.json``, the table row and the videos of the newest take."""
    _tear(_file(root, 'meta/episodes', 2))
    (root / 'meta' / 'info.json').write_bytes(b'')
    _file(root, 'videos/observation.images.scene', 2).unlink()


def _nothing_counts_it_and_it_has_no_rows(root):
    _nothing_counts_it(root)
    _tear(_file(root, 'data', 2))


def _its_save_never_got_to_the_table(root):
    _file(root, 'meta/episodes', 2).unlink()
    info = V.read_info(root)
    (root / 'meta' / 'info.json').write_text(json.dumps({**info, 'total_episodes': 2}), encoding='utf-8')


def _its_save_was_killed_at_the_rows(root):
    """No table file, and ``info.json`` does not count it yet: a torn file with rows is all there is of it."""
    _tear(_file(root, 'data', 2))
    _file(root, 'meta/episodes', 2).unlink()
    info = V.read_info(root)
    (root / 'meta' / 'info.json').write_text(json.dumps({**info, 'total_episodes': 2}), encoding='utf-8')


@needs_lerobot
@pytest.mark.parametrize('sessions, harm, left_out', [
    (((12,), (13,), (14,)), _another_take_of_that_length, [2]),
    (((12,), (13,), (14,)), _one_row_less, [2]),
    (((12,), (13,), (14,)), _no_text_for_its_task, [2]),
    (((12,), (13,), (14,)), _the_others_have_no_quantiles, [2]),
    (((12,), (13,), (14,)), _nothing_counts_it, [2]),
    (((12,), (13,), (14,)), _nothing_counts_it_and_it_has_no_rows, [2]),
    (((12,), (13,), (14,)), _its_save_never_got_to_the_table, [2]),
    (((12,), (13,), (14,)), _its_save_was_killed_at_the_rows, [2]),
    (((12,), (13,), (14,)), lambda root: _tear(_file(root, 'data', 1)), [1]),
    (((12, 13), (14, 15), (12, 13)), lambda root: (_tear(_file(root, 'meta/episodes', 1)), _tear(_file(root, 'data', 1))), [2, 3]),
    (((12, 13, 14),), _the_last_was_never_appended, [2]),
    (((12, 12), (14,)), _rows_that_begin_inside_a_take, [0, 1]),
    (((12,), (12,), (12,)), _two_tables_and_a_video_of_the_first, [0]),
    (((12,), (13, 14)), lambda root: (_tear(_file(root, 'meta/episodes', 1)), _tear(root / 'meta' / 'tasks.parquet')), [2]),
    (((12, 13, 14), (15,)), _the_video_ends_inside_a_take, [1, 2]),
    (((12,), (13,), (14,)), lambda root: (root / EPISODES / 'notes.parquet').write_bytes(b'x'), []),
], ids=lambda v: getattr(v, '__name__', '').strip('_') or None)
def test_a_row_is_only_made_of_what_the_files_prove(tmp_path, sessions, harm, left_out):
    """No take of rows and videos that are not known to belong together, and every take that goes is named, also one that
    neither ``info.json`` nor the table count any more."""
    dataset = tmp_path / 'lena' / 'omx_f_a'
    root = build_real_dataset(dataset, sessions=sessions, tasks={0: 'Hebe.', 1: 'Hebe.', 2: 'Lege.'})
    was = V.Source(root)
    identities = [V.episode_identity(was, e) for e in range(len(was.episodes))]
    harm(root)
    src = V.salvage(root, dataset.name)
    assert src.left_out == left_out
    assert [V.episode_identity(src, e) for e in range(len(src.episodes))] == [
        i for n, i in enumerate(identities) if n not in left_out]


# ── whose pictures they are ──────────────────────────────────────────────────

def _losing(monkeypatch, take, frames, cameras):
    """An encoder too slow for some pictures of one take: LeRobot drops them, says so in its log and saves the take."""
    from lerobot.datasets.video_utils import StreamingVideoEncoder as Encoder
    began, fed = [-1], {}
    start, feed = Encoder.start_episode, Encoder.feed_frame

    def begins(self, *a, **k):
        began[0] += 1
        fed.clear()
        return start(self, *a, **k)

    def feed_frame(self, key, image):
        fed[key] = fed.get(key, 0) + 1
        if not (began[0] == take and key.endswith(cameras) and 3 < fed[key] <= 3 + frames):
            feed(self, key, image)
    monkeypatch.setattr(Encoder, 'start_episode', begins)
    monkeypatch.setattr(Encoder, 'feed_frame', feed_frame)


def _failing(monkeypatch, take, camera, appended):
    """A save that fails at one camera, before or after its pictures were appended."""
    from lerobot.datasets.dataset_writer import DatasetWriter
    save, left = DatasetWriter._save_episode_video, [1]

    def once(self, key, episode, temp_path=None):
        if episode == take and key.endswith(camera) and left:
            if appended:
                save(self, key, episode, temp_path=temp_path)
            left.clear()
            raise OSError(28, 'No space left on device')
        return save(self, key, episode, temp_path=temp_path)
    monkeypatch.setattr(DatasetWriter, '_save_episode_video', once)


def _full_before(monkeypatch, *episodes):
    """The video files are full before these episodes, as LeRobot finds them at 200 MB."""
    from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
    from lerobot.datasets.dataset_writer import DatasetWriter
    save, limit = DatasetWriter._save_episode_video, [200]

    def saved(self, key, episode, temp_path=None):
        limit[0] = 0 if episode in episodes else 200
        return save(self, key, episode, temp_path=temp_path)
    monkeypatch.setattr(DatasetWriter, '_save_episode_video', saved)
    monkeypatch.setattr(LeRobotDatasetMetadata, 'video_files_size_in_mb', property(lambda self: limit[0]))


def _known_identities(root):
    """Of every take that LeRobot's own table row finds whole: what no repair may ever change."""
    src, out = V.Source(root), {}
    for ep in range(len(src.episodes)):
        try:
            V.prove(src, ep)
            out[ep] = V.episode_identity(src, ep)
        except V.SurgeryError:
            continue
    return out


def _kept(root, name='omx_f_a'):
    """{number: identity} of the takes a repair would build from, and the numbers it names."""
    src = V.salvage(root, name)
    return {row['episode_index']: V.episode_identity(src, ep) for ep, row in enumerate(src.episodes)}, src.left_out


@needs_lerobot
@pytest.mark.parametrize('cameras', [('scene',), ('scene', 'gripper')], ids=['one camera', 'both'])
@pytest.mark.parametrize('last', [12, 13])
def test_lost_pictures_cost_their_own_take_and_move_no_other(tmp_path, monkeypatch, last, cameras):
    """As many pictures lost in the first take as the last one has: 90 pictures „were“ the first three takes, and each came
    back under the pictures of the next (T-M1, 2026-12-24). An odd number made the repair refuse everything instead."""
    _losing(monkeypatch, 0, last, cameras)
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((30, 30, 30, last),))
    whole = _known_identities(root)
    assert sorted(whole) == [1, 2, 3]
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == (whole, [0])


@needs_lerobot
@pytest.mark.parametrize('full, torn, left_out', [
    ((2, 4), [1], []), ((2, 4), [0], []), ((2, 4), [0, 1], []), ((5,), [0], [5]), ((5,), [0, 1], [5, 6, 7]),
], ids=['the next lesson', 'the rolled one', 'both', 'only the last take is in the next file', 'and the lesson behind it'])
def test_a_video_that_was_full_goes_on_in_the_next_file(tmp_path, monkeypatch, full, torn, left_out):
    """LeRobot opens a new video file at a size, and the rows stay in theirs: the next lesson's takes came back under the
    second video of the lesson before. One take alone in the next file may be another lesson's, so it is left out, and then
    nobody knows where the next lesson begins."""
    _full_before(monkeypatch, *full)
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,) * 6, (12, 12)))
    whole = _known_identities(root)
    assert len(whole) == 8 and len(list((root / 'videos').rglob('*.mp4'))) == 2 * (len(full) + 2)
    for n in torn:
        _tear(_file(root, 'meta/episodes', n))
    assert _kept(root) == ({n: i for n, i in whole.items() if n not in left_out}, left_out)


@needs_lerobot
@pytest.mark.parametrize('camera', ['gripper', 'scene'])
@pytest.mark.parametrize('appended', [False, True], ids=['before its pictures', 'after its pictures'])
@pytest.mark.parametrize('torn', [False, True], ids=['the table is whole', 'the table is torn'])
def test_behind_a_save_that_failed_nobody_knows_whose_pictures_they_are(tmp_path, monkeypatch, camera, appended, torn):
    """Before the per-episode checkpoint a collision could take the error stop, and the lesson went on. The failed save's
    pictures stay in the video, and LeRobot's own table gives every take behind it those of the take before."""
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper
    _failing(monkeypatch, 1, camera, appended)
    save = LeRobotDatasetWrapper.save_episode

    def goes_on(self, *a, **k):
        try:
            save(self, *a, **k)
        except OSError:
            self.clear_episode_buffer(delete_images=False)
    monkeypatch.setattr(LeRobotDatasetWrapper, 'save_episode', goes_on)
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,) * 5, (12,)))
    rows = pq.read_table(_file(root, 'data', 0))
    assert [rows['episode_index'].to_pylist().count(n) for n in range(4)] == [12, 24, 12, 12]
    first, last = (V.episode_identity(V.Source(root), n) for n in (0, 4))
    if torn:
        _tear(_file(root, 'meta/episodes', 0))
        assert _kept(root) == ({4: last}, [0, 1, 2, 3])
    else:
        assert _kept(root) == ({0: first, 4: last}, [1, 2, 3])
        with pytest.raises(V.SurgeryError) as e:                    # deleting the hurt take would keep the wrong pairs for good
            V.assemble(tmp_path / 'out', [(V.Source(root), n) for n in (0, 2, 3, 4)], 'lena/out')
        assert (e.value.code, 'behind a save that failed' in str(e.value)) == ('layout', True)


@needs_lerobot
@pytest.mark.parametrize('sessions, kept', [(((12, 12, 12),), []), (((12,), (12,)), [0, 1])], ids=['a lesson in one file', 'one take a file'])
def test_without_the_encoders_name_only_a_lesson_of_one_take_has_an_order(tmp_path, sessions, kept):
    """Another encoder, a dataset from elsewhere: three takes of 12 pictures, or two of them and one that lost none?"""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=sessions)
    whole = _known_identities(root)
    for video in (root / 'videos').rglob('*.mp4'):
        video.write_bytes(video.read_bytes().replace(b'x264 - core', b'h264 - name'))
    for table in (root / EPISODES).glob('*.parquet'):
        _tear(table)
    if not kept:
        with pytest.raises(V.SurgeryError) as e:
            V.salvage(root, 'omx_f_a')
        assert e.value.code == 'broken'
        return
    takes, left_out = _kept(root)
    assert sorted(takes) == kept and left_out == [] and len(whole) == 2


@needs_lerobot
def test_a_nameless_video_as_long_as_the_first_take_is_nobodys(tmp_path):
    """The number fits, and it is the second take's: nothing in the file says so."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12, 12, 12), (12,)))
    whole = _known_identities(root)
    for camera in ('gripper', 'scene'):
        video = _file(root, f'videos/observation.images.{camera}', 0)
        V.write_clip(video, 12 / 30, 24 / 30, 12, video.with_name('second.mp4'))
        video.write_bytes(video.with_name('second.mp4').read_bytes().replace(b'x264 - core', b'h264 - name'))
        video.with_name('second.mp4').unlink()
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == ({3: whole[3]}, [0, 1, 2])


@needs_lerobot
def test_pictures_of_more_takes_than_the_rows_have_are_another_lessons(tmp_path):
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12, 12, 12), (12,)))
    whole = _known_identities(root)
    rows = _file(root, 'data', 0)
    pq.write_table(pq.read_table(rows).slice(0, 24), rows)
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == ({3: whole[3]}, [0, 1, 2])


@needs_lerobot
@pytest.mark.parametrize('take', [1, 3])
def test_a_beginning_that_is_missing_ends_the_order(tmp_path, take):
    """The encoder's name is gone from one packet: from there on every take would be the one behind it."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,) * 4, (12,)))
    whole = _known_identities(root)
    video = _file(root, 'videos/observation.images.scene', 0)
    parts = video.read_bytes().split(b'x264 - core')
    video.write_bytes(b'x264 - core'.join(parts[:take + 1]) + b'h264 - name' + b'x264 - core'.join(parts[take + 1:]))
    _tear(_file(root, 'meta/episodes', 0))
    takes, left_out = _kept(root)
    assert takes == {n: i for n, i in whole.items() if n < take - 1 or n == 4} and left_out == list(range(take - 1, 4))


@needs_lerobot
def test_an_older_lessons_pictures_are_never_the_last_takes(tmp_path, monkeypatch):
    """A lesson that rolled into a second file and never got its table left it there. The next lesson writes over the first
    files; its last save fails at the pictures, and its rows are one take more than its video."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12, 12, 12),))
    whole = _known_identities(root)
    for camera in ('gripper', 'scene'):
        video = _file(root, f'videos/observation.images.{camera}', 0)
        V.write_clip(video, 12 / 30, 24 / 30, 12, video.with_name('file-001.mp4'))          # somebody else's 12 pictures
        V.write_clip(video, 0.0, 24 / 30, 24, video.with_name('shorter.mp4'))
        os.replace(video.with_name('shorter.mp4'), video)
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == ({n: whole[n] for n in (0, 1)}, [2])


@needs_lerobot
def test_a_row_is_made_only_when_every_picture_decodes(tmp_path):
    """A few other bits make „the sequence ends here“ of a picture: every packet is there, the decoder says nothing, and one
    picture is missing."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12, 12, 12),))
    whole = _known_identities(root)
    video = _file(root, 'videos/observation.images.scene', 0)
    with av.open(str(video)) as c:
        at, size = [(p.pos, p.size) for p in c.demux(video=0) if p.pts is not None][17]
    data, end = bytearray(video.read_bytes()), at + size
    while at < end:                                                 # length, then type, of every unit in the packet
        data[at + 4] = data[at + 4] & 0xe0 | 10
        at += 4 + int.from_bytes(data[at:at + 4], 'big')
    video.write_bytes(data)
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == ({n: whole[n] for n in (0, 2)}, [1])


@needs_lerobot
@pytest.mark.parametrize('cut, left_out', [('inside', [1, 2, 3]), ('before', [1, 2, 3])])
def test_a_torn_video_loses_its_place_in_the_lesson(tmp_path, monkeypatch, cut, left_out):
    """The first of a lesson's two videos ends too early, and the next one's takes would move up."""
    _full_before(monkeypatch, 2)
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,) * 4,))
    whole = _known_identities(root)
    video = _file(root, 'videos/observation.images.scene', 0)
    with av.open(str(video)) as c:
        at = [(p.pos, p.size) for p in c.demux(video=0) if p.pts is not None][12]
    video.write_bytes(video.read_bytes()[:at[0] + (at[1] // 2 if cut == 'inside' else 0)])
    _tear(_file(root, 'meta/episodes', 0))
    assert _kept(root) == ({0: whole[0]}, left_out)


@needs_lerobot
def test_a_video_without_one_picture_does_not_lead_to_the_next_lessons(tmp_path):
    """Its index says none and it holds none, so nothing is missing in it, and the next file looked like its second one."""
    root = build_real_dataset(tmp_path / 'lena' / 'omx_f_a', sessions=((12,), (12,)))
    whole = _known_identities(root)
    for camera in ('gripper', 'scene'):
        video = _file(root, f'videos/observation.images.{camera}', 0)
        data = bytearray(video.read_bytes())
        for table in (b'stts', b'stsc', b'stsz', b'stco', b'ctts'):
            at = data.find(table) + (12 if table == b'stsz' else 8)
            data[at:at + 4] = bytes(4)
        video.write_bytes(data)
        with av.open(str(video)) as c:
            assert [(s.frames, len([p for p in c.demux(s) if p.size])) for s in c.streams.video] == [(0, 0)]
    for table in (0, 1):
        _tear(_file(root, 'meta/episodes', table))
    assert _kept(root) == ({1: whole[1]}, [0])


@needs_lerobot
def test_an_intact_interrupted_dataset_only_loses_its_marker_and_temp_folders(tmp_path):
    dataset = tmp_path / 'lena' / 'omx_f_intact'
    root = build_real_dataset(dataset, sessions=((12, 13),))
    stray = root / 'tmpab12cd_9'
    stray.mkdir()
    (stray / 'observation.images.scene_streaming.mp4').write_bytes(b'\x00' * 64)
    _marker(dataset).write_text('{}', encoding='utf-8')
    digest = tree_digest(root / 'data'), tree_digest(root / 'meta'), tree_digest(root / 'videos')
    assert _repair(dataset) == {'intact': True, 'rebuilt': False, 'kept': 2, 'lost': 0, 'left_out': []}
    assert (tree_digest(root / 'data'), tree_digest(root / 'meta'), tree_digest(root / 'videos')) == digest
    assert not _marker(dataset).exists() and not stray.exists()


def test_a_session_that_died_before_its_first_take_leaves_nothing_to_repair(tmp_path):
    """No note says so when an older release recorded it. The boot looks at it, and it is an empty dataset again."""
    dataset = tmp_path / 'lena' / 'omx_f_a'
    (dataset / 'meta').mkdir(parents=True)
    (dataset / 'meta' / 'info.json').write_text('{"total_episodes": 0}', encoding='utf-8')
    _marker(dataset).write_text('{}', encoding='utf-8')
    assert _repair(dataset, rebuild=False) == {'intact': True, 'rebuilt': False, 'kept': 0, 'lost': 0, 'left_out': []}
    assert not _marker(dataset).exists()


@needs_lerobot
def test_the_boot_judgement_never_rebuilds(tmp_path):
    dataset = tmp_path / 'lena' / 'omx_f_boot'
    root = build_real_dataset(dataset, sessions=((12,),))
    _hard_killed_resumed_session(root, n=8)
    _marker(dataset).write_text('{}', encoding='utf-8')
    digest = tree_digest(root)
    assert _repair(dataset, rebuild=False) == {'intact': False, 'rebuilt': False, 'kept': None, 'lost': None,
                                               'left_out': None}
    assert tree_digest(root) == digest and _marker(dataset).exists()
