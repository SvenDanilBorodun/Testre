#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""LeRobot's own calls to the Hub, which carry no token, are never made (spec C, C5-06 acceptance 6), and nothing it
finds there ever gets into a dataset on the robot (2026-12-23).

LeRobot asks the Hub for what it does not find on the disk and downloads it into the dataset's folder.
``data_processing/lerobot_local.py`` closes that way, on LeRobot 0.6.1 (the native engine) and 0.5.1 (the images;
``native/tests/fence/test_server_on_lerobot051.py`` runs this file there). The recorder's own Start is counted in
``native/tests/smokes/test_recorder_resume.py``.
"""

import ast
from pathlib import Path
import shutil

import pytest

pytest.importorskip('lerobot')

import lerobot_hub_spy as spy  # noqa: E402
import loopback_hub  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import hf_token_store as store  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper  # noqa: E402
from test_v3_surgery_layout import build_real_dataset  # noqa: E402

NS = 'lena-schmidt'


def open_dataset(name, root):
    from physical_ai_server.data_processing.lerobot_local import LeRobotDataset
    return LeRobotDataset(name, root=root)


@pytest.fixture()
def hub(tmp_path, monkeypatch):
    """A Hub that would answer, and the student's token in memory."""
    from huggingface_hub import constants, set_client_factory
    from huggingface_hub.utils._http import default_client_factory
    (tmp_path / 'hub').mkdir()
    monkeypatch.setenv(store.MEMORY_ENV, '1')
    monkeypatch.setattr(constants, 'HF_HUB_DISABLE_IMPLICIT_TOKEN', True)
    monkeypatch.setattr(constants, 'HF_HUB_OFFLINE', False)
    monkeypatch.setattr(constants, 'HF_HUB_DISABLE_XET', True)
    spy.ASKED.clear()
    spy.install()
    store.take(loopback_hub.LENA)
    with loopback_hub.server(tmp_path / 'hub') as running:
        monkeypatch.setattr(constants, 'ENDPOINT', running.endpoint)
        monkeypatch.setattr(constants, 'HUGGINGFACE_CO_URL_TEMPLATE',
                            running.endpoint + '/{repo_id}/resolve/{revision}/{filename}')
        yield running
    store.take('')
    set_client_factory(default_client_factory)


@pytest.fixture()
def dataset(hub, tmp_path):
    """Recorded in two sessions, the second one resumed."""
    path = tmp_path / 'datasets' / NS / 'omx_f_a'
    build_real_dataset(P.live_dir(path) if P.generations_on() else path, sessions=((12, 13), (12,)))
    return path


def test_recording_resuming_and_a_checkpoint(dataset):
    whole = LeRobotDatasetWrapper(f'{NS}/omx_f_a', root=str(P.live_dir(dataset)))
    assert whole.num_episodes == 3
    recorder = LeRobotDatasetWrapper.resume(f'{NS}/omx_f_a', root=str(P.live_dir(dataset)))
    recorder.finalize()
    recorder.reopen().finalize()
    assert spy.ASKED == []


def test_every_edit(dataset, tmp_path):
    other = tmp_path / 'datasets' / NS / 'omx_f_b'
    build_real_dataset(P.live_dir(other) if P.generations_on() else other, sessions=((12,),), seed=1)
    E.split_episodes_v3(str(dataset), [2], str(dataset.with_name('omx_f_teil')))
    E.merge_datasets_v3([str(dataset), str(other)], str(dataset.with_name('omx_f_beide')))
    E.delete_episodes_v3(str(dataset), [0])
    assert spy.ASKED == []


def test_a_download(hub, tmp_path):
    """The Hub is asked, for a private dataset and as its owner, and never by LeRobot, which opens the finished copy
    under a name that is nobody's."""
    head = hub.store.put_tree(f'{NS}/omx_f_c', build_real_dataset(tmp_path / 'src', sessions=((12, 13),)), private=True)
    target = tmp_path / 'datasets' / NS / 'omx_f_c'
    target.parent.mkdir(parents=True)
    HS.download(store.hub_api(), f'{NS}/omx_f_c', head, target, mode='new', disk_floor=0)
    assert (P.live_dir(target) / 'meta' / 'info.json').is_file()
    assert {token for *_, token in hub.asked('omx_f_c')} == {loopback_hub.LENA} and spy.ASKED == []


LOST = {'info.json': 'meta/info.json', 'the task table': 'meta/tasks.parquet', 'the episode table': 'meta/episodes',
        'an old episode table': 'meta/episodes/chunk-000/file-000.parquet', 'every row': 'data',
        'the rows of an old session': 'data/chunk-000/file-000.parquet',
        'an old video': 'videos/observation.images.scene/chunk-000/file-000.mp4', 'nothing': None}


def _bytes(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('lost', LOST)
def test_nothing_replaces_a_dataset_by_the_older_one_on_the_hub(hub, dataset, lost, monkeypatch):
    """The student uploaded two episodes and recorded a third; then a file is missing on the disk. LeRobot took that for
    „this dataset is not here“ and downloaded the Hub's older copy into the folder: ``info.json`` counted two episodes
    again, the third was gone, and the next take was recorded over it (2026-12-23). What is missing comes up instead."""
    live = P.live_dir(dataset)
    older = dataset.with_name('older')
    build_real_dataset(older, sessions=((12, 13),))
    for name in (f'{NS}/omx_f_a', 'integrity/check', 'verify/check'):       # the last two: a name a stranger could own
        hub.store.put_tree(name, older, private=False)
    if lost != 'nothing':
        shutil.rmtree(live / LOST[lost]) if (live / LOST[lost]).is_dir() else (live / LOST[lost]).unlink()
    monkeypatch.setattr(spy, 'answers', True)                               # the Hub is there, and answers LeRobot too
    before, reads = _bytes(live), {}
    for name, opens in {
            'the Start': lambda: LeRobotDatasetWrapper(f'{NS}/omx_f_a', root=str(live)),
            'the recorder': lambda: LeRobotDatasetWrapper.resume(f'{NS}/omx_f_a', root=str(live)).finalize(),
            'the gate': lambda: V.integrity(live),
            'an edit': lambda: V.verify(live, []) == [] or pytest.fail('a missing file is a problem'),
            'the download': lambda: open_dataset('download/check', live)}.items():
        try:
            opens()
        except (Exception, pytest.fail.Exception) as e:
            reads[name] = e
        assert _bytes(live) == before, f'{name} changed the dataset'
    assert spy.ASKED == [] and hub.asked('omx_f_a') == hub.asked('check') == []
    if lost == 'nothing':
        assert set(reads) == {'an edit'}                                    # it has no part to compare
        return
    assert {'the gate', 'an edit'} <= set(reads)
    if lost == 'an old episode table':                                      # LeRobot takes the tables that are there
        return
    if lost not in ('every row', 'the rows of an old session', 'an old video'):     # recording reads the metadata alone
        assert isinstance(reads['the recorder'], (FileNotFoundError, NotADirectoryError)), reads
    for who in ('the Start', 'the download'):
        assert isinstance(reads[who], (FileNotFoundError, NotADirectoryError)), (who, reads.get(who))
        assert 'download' not in str(reads[who]), 'it says what is missing, not what LeRobot wanted to do about it'


def test_each_of_the_two_things_lerobot_asks_the_hub_with_is_closed():
    """``get_safe_version`` comes first and raises, so nothing else notices when the download itself is open again."""
    from lerobot.datasets import dataset_metadata, lerobot_dataset
    for module in (dataset_metadata, lerobot_dataset):
        for name in ('get_safe_version', 'snapshot_download'):
            with pytest.raises(FileNotFoundError):
                getattr(module, name)(f'{NS}/omx_f_a')
    assert spy.ASKED == []


def test_everything_that_opens_a_dataset_takes_lerobots_class_from_the_one_place():
    """A new ``from lerobot.datasets.lerobot_dataset import LeRobotDataset`` elsewhere would open one before that place
    has closed the way."""
    package = Path(E.__file__).resolve().parents[1]
    names = {}
    for path in package.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.ImportFrom) and (node.module or '').startswith('lerobot'):
                found = {a.name for a in node.names} & {'LeRobotDataset', 'LeRobotDatasetMetadata', 'lerobot_dataset',
                                                        'dataset_metadata', 'StreamingLeRobotDataset', 'aggregate_datasets'}
                if found:
                    names.setdefault(path.name, set()).update(found)
            elif isinstance(node, ast.Import):
                assert not [a.name for a in node.names if a.name.startswith('lerobot.datasets')], path
    assert set(names) == {'lerobot_local.py'}, names
