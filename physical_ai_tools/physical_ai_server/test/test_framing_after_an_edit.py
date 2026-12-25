# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two windows of the tower camera never meet in one dataset, whatever happened to it before (2.41.14, P8).

Whoever judges the framing reads it from the dataset's stamp: a Start before it records on, the check before two datasets
become one, and the edit that writes the stamp of its output. So every edit has to leave the framing readable behind it,
„Reparieren“ and a cut-off edit too, and a stamp that cannot be read just now says nothing: never „another framing“, never
„no stamp“, never „unknown“, which would refuse nothing. With the real edit engine, on LeRobot 0.5.1 and 0.6.1, in the
images' layout and in generations.
"""

import gc
import hashlib
import os
from pathlib import Path
import shutil

import pytest

pytest.importorskip('lerobot')
pytest.importorskip('av')

from physical_ai_server import scene_provenance as SP  # noqa: E402
from physical_ai_server.daten import texts_de  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker, hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from test_v3_surgery_layout import build_real_dataset  # noqa: E402


def _id(template, quality):
    return hashlib.sha256(SP.FRAMING_TEMPLATES[template][1].format(q=quality).encode()).hexdigest()[:12]


OLD, OLD_PI, NEW, NEW_PI = _id(0, 80), _id(0, 95), _id(2, 80), _id(2, 95)
STAMP = 'edubotics_scene_camera.json'


@pytest.fixture(params=['generations'] if PC.WINDOWS else ['today', 'generations'])
def ns(tmp_path, monkeypatch, request):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', request.param == 'generations')
    folder = tmp_path.resolve() / 'lena'
    folder.mkdir()
    return folder


@pytest.fixture(scope='module')
def recorded(tmp_path_factory):
    """Two datasets as the recorder writes them, a session a file."""
    made = tmp_path_factory.mktemp('made')
    return {name: build_real_dataset(made / 'lena' / name, sessions=sessions, seed=seed) for name, sessions, seed in (
        ('omx_f_a', ((12,), (13,), (14,)), 0), ('omx_f_b', ((15,), (16,)), 7))}


def _dataset(ns, recorded, name, profile_id):
    dataset = ns / name
    shutil.copytree(recorded[name], P.new_dir(dataset) if P.generations_on() else dataset)
    HS.recover(dataset)
    if profile_id != 'legacy':
        SP.write_stamp(P.live_dir(dataset), profile_id, None)
    return dataset


def _framing(dataset):
    root = P.live_dir(dataset)
    return SP.dataset_profile(root), SP.framing_of(SP.dataset_profile_id(root))


def _tree(ns):
    return {str(p.relative_to(ns)): p.read_bytes() for p in ns.rglob('*') if p.is_file() and '.lock' not in p.name}


def _run(ns, **payload):
    return edit_worker.run_edit(payload, root=ns.parent)


def _torn_table(dataset):
    table = min((P.live_dir(dataset) / 'meta' / 'episodes').rglob('*.parquet'))
    table.write_bytes(table.read_bytes()[:20])


def _empty_info(dataset):
    (P.live_dir(dataset) / 'meta' / 'info.json').write_text('', encoding='utf-8')


def _merge(ns, *names, out='omx_f_beide'):
    return _run(ns, mode='merge', merge_dataset_list=[str(ns / n) for n in names], output_path=str(ns / out))


def _keep_both(ns, recorded, profile_id):
    """„Beide behalten“ of omx_f_a with an online copy that holds the takes of omx_f_b."""
    copy = HS.tmp_path_of(ns / 'omx_f_a', 'keep')
    shutil.copytree(recorded['omx_f_b'], copy)
    SP.write_stamp(copy, profile_id, None)
    return _run(ns, mode='union', dataset_path=str(ns / 'omx_f_a'), hub_copy_path=str(copy), base_copy_path=None,
                hub_sha='c' * 40, hub_trees={})


@pytest.mark.parametrize('way', ['delete', 'split', 'a torn table', 'an empty info.json', 'keep both', 'merge'])
def test_no_edit_forgets_the_framing(ns, recorded, way):
    """And the dataset is then refused to a robot with the other window, and to a merge with one of it."""
    a = _dataset(ns, recorded, 'omx_f_a', OLD)
    after = [a]
    if way == 'delete':
        said = _run(ns, mode='delete', delete_dataset_path=str(a), delete_episode_num=[0])
    elif way == 'split':
        said = _run(ns, mode='split', dataset_path=str(a), new_path=str(ns / 'omx_f_teil'), episodes=[0])
        after.append(ns / 'omx_f_teil')
    elif way == 'keep both':
        said = _keep_both(ns, recorded, OLD_PI)
    elif way == 'merge':
        _dataset(ns, recorded, 'omx_f_b', OLD_PI)
        said = _merge(ns, 'omx_f_a', 'omx_f_b')
        after.append(ns / 'omx_f_beide')
    else:
        (_torn_table if way == 'a torn table' else _empty_info)(a)
        S.session_marker_path(a).write_text('{}', encoding='utf-8')
        said = _run(ns, mode='repair', dataset_path=str(a))
        assert (said['kept'], said['rebuilt']) == (3, True), said
    assert said['success'], said
    _dataset(ns, recorded, 'omx_f_b', NEW) if way != 'merge' else SP.write_stamp(P.live_dir(ns / 'omx_f_b'), NEW, None)
    for dataset in after:
        assert _framing(dataset) == ('tower_v1', 'w1280x960+320+60'), dataset.name
        then = SP.dataset_profile_id(P.live_dir(dataset), PC.unreadable)
        assert SP.framing_refused(then, NEW) and SP.framing_refused(then, NEW_PI) and not SP.framing_refused(then, OLD)
        refused = _merge(ns, dataset.name, 'omx_f_b', out='omx_f_nie')
        assert (refused['success'], refused['code']) == (False, 'incompatible'), refused


def test_a_build_that_failed_writes_nothing_when_python_frees_it(ns, recorded, monkeypatch):
    """LeRobot writes its table of episodes once more when the object goes, behind our removal of the build. On a full disk that
    left the new name of a split behind: a card „leer“ that no start took away."""
    a, built = _dataset(ns, recorded, 'omx_f_a', OLD), []
    from physical_ai_server.data_processing.lerobot_local import LeRobotDatasetMetadata
    before, real = _tree(ns), LeRobotDatasetMetadata.save_episode

    def full(meta, *args, **kwargs):
        real(meta, *args, **kwargs)
        built.append(1)
        if len(built) == 2:                                # the first episode's row is in memory
            raise OSError(28, 'No space left on device')
    with monkeypatch.context() as pc:
        pc.setattr(LeRobotDatasetMetadata, 'save_episode', full)
        said = _run(ns, mode='split', dataset_path=str(a), new_path=str(ns / 'omx_f_teil'), episodes=[0, 1])
    gc.collect()
    HS.recover(ns / 'omx_f_teil')
    assert (said['success'], said['message'], len(built)) == (False, texts_de.NOT_NOW_DE, 2)
    assert _tree(ns) == before and not (ns / 'omx_f_teil').exists()


@pytest.mark.parametrize('way', ['merge', 'keep both'])
def test_two_framings_are_refused_in_words_and_change_nothing(ns, recorded, way):
    a = _dataset(ns, recorded, 'omx_f_a', OLD)
    if way == 'merge':
        _dataset(ns, recorded, 'omx_f_b', NEW)
    before = _tree(ns)
    said = _merge(ns, 'omx_f_a', 'omx_f_b') if way == 'merge' else _keep_both(ns, recorded, NEW)
    assert (said['success'], said['code']) == (False, 'incompatible') and 'Szenen-Kamera' in said['message'], said
    assert _tree(ns) == before, 'nor is one of them called damaged'
    assert _framing(a) == ('tower_v1', 'w1280x960+320+60')


@pytest.mark.parametrize('way', ['merge', 'keep both', 'delete', 'split', 'repair'])
def test_a_stamp_that_does_not_answer_is_no_framing_and_no_missing_stamp(ns, recorded, monkeypatch, way):
    """„No stamp“ would make a dataset of the tower one without it, for good, and „unknown“ refuses nothing."""
    a = _dataset(ns, recorded, 'omx_f_a', OLD)
    if way == 'merge':
        _dataset(ns, recorded, 'omx_f_b', OLD)
    if way == 'repair':
        _torn_table(a)
        S.session_marker_path(a).write_text('{}', encoding='utf-8')
    before, opened = _tree(ns), os.open
    # Two datasets are asked for their camera and for their window, by the edit and by its engine, and for the stamp of the
    # output. Each reader has to hear the silence itself: an I/O error comes once and the next one is answered; a file
    # somebody holds is waited for, so it stays.
    silent_at = range(5 if way in ('merge', 'keep both') else 1)
    for trouble, answers in ((trouble, answers) for answers in silent_at for trouble in (
            OSError(5, 'Input/output error'), PermissionError(13, 'Permission denied'))):
        asked = []

        def no_answer(path, *args, **kwargs):
            if str(path).endswith('meta' + os.sep + STAMP) and str(P.live_dir(a)) in str(path):
                asked.append(path)
                if len(asked) == answers + 1 or (len(asked) > answers and trouble.errno == 13):
                    raise trouble
            return opened(path, *args, **kwargs)
        with monkeypatch.context() as pc:
            pc.setattr(os, 'open', no_answer)
            said = {'merge': lambda: _merge(ns, 'omx_f_a', 'omx_f_b'), 'keep both': lambda: _keep_both(ns, recorded, OLD),
                    'delete': lambda: _run(ns, mode='delete', delete_dataset_path=str(a), delete_episode_num=[0]),
                    'split': lambda: _run(ns, mode='split', dataset_path=str(a), new_path=str(ns / 'omx_f_t'), episodes=[0]),
                    'repair': lambda: _run(ns, mode='repair', dataset_path=str(a))}[way]()
        busy = PC.is_busy(trouble)
        assert (said['success'], said['message']) == (False, texts_de.DATASET_FILE_BUSY_DE if busy else texts_de.NOT_NOW_DE)
        assert _tree(ns) == before, (trouble, answers)
        assert len(asked) > answers, 'it was never asked so often'


def test_a_backup_that_lost_its_stamp_is_no_whole_one(ns, recorded, monkeypatch):
    """Releases before 2.41.14 removed a backup under its own name. Put back without its stamp, a dataset of the tower
    was one without it: refused to its own robot, and open to every other."""
    if P.generations_on():
        return                                            # no backup, no name to lose
    a, new = _dataset(ns, recorded, 'omx_f_a', OLD), ns / 'omx_f_teil'
    bak = Path(f'{a}.bak_edit')
    E.split_episodes_v3(str(a), [0], str(new))
    shutil.copytree(recorded['omx_f_a'], bak)              # as the dead worker left it: all but the stamp
    S.write_json_atomic(S.journal_path(a), {'op': 'split', 'path': str(a), 'new': str(new), 'records': {}})
    shutil.rmtree(new)                                    # the student's own wish
    names = os.listdir
    for silent in (bak, a):
        def shut(path='.'):
            if str(path) == str(silent / 'meta'):
                raise OSError(5, 'Input/output error', str(path))
            return names(path)
        with monkeypatch.context() as pc, pytest.raises(OSError):
            pc.setattr(os, 'listdir', shut)
            E.recover_split(a)
        assert bak.exists() and S.journal_path(a).exists(), 'judged by nobody who cannot see it'
    E.recover_split(a)
    assert _framing(a) == ('tower_v1', 'w1280x960+320+60') and not bak.exists() and not new.exists()
    assert len(V.Source(a).episodes) == 2, 'the dataset he saw'


def test_a_whole_backup_comes_back_over_a_dataset_that_lost_its_tables(ns, recorded):
    if P.generations_on():
        return
    a = _dataset(ns, recorded, 'omx_f_a', OLD)
    shutil.copytree(a, f'{a}.bak_edit')
    S.write_json_atomic(S.journal_path(a), {'op': 'split', 'path': str(a), 'new': str(ns / 'omx_f_teil'),
                                            'records': {'path': {'files': S.files_manifest(a)}}})
    shutil.rmtree(a / 'meta')                             # an undo that was cut off had begun to remove it
    E.recover_split(a)
    assert _framing(a) == ('tower_v1', 'w1280x960+320+60') and len(V.Source(a).episodes) == 3
