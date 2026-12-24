#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""LeRobot's own calls to the Hub, which carry no token, are never made (spec C, C5-06 acceptance 6).

LeRobot asks the Hub for what it does not find on the disk. The recorder, Daten's edits and the download open only what
is there, so on a dataset that is whole the count of its requests is zero, on LeRobot 0.6.1 (the native engine) and
0.5.1 (the images; ``native/tests/fence/test_server_on_lerobot051.py`` runs this file there). The recorder's own Start
is counted in ``native/tests/smokes/test_recorder_resume.py``.
"""

import shutil

import pytest

pytest.importorskip('lerobot')

import lerobot_hub_spy as spy  # noqa: E402
import loopback_hub  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import hf_token_store as store  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper  # noqa: E402
from test_v3_surgery_layout import build_real_dataset  # noqa: E402

NS = 'lena-schmidt'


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


@pytest.mark.parametrize('lost', ['meta/info.json', 'data'])
def test_the_spy_sees_it_ask_for_what_is_lost_and_as_nobody(dataset, lost):
    """The one way it does ask: a copy with a part missing. It asks without a token, so no private dataset comes back
    and none is given away; the Start then says that the dataset cannot be opened."""
    live = P.live_dir(dataset)
    shutil.rmtree(live / lost) if (live / lost).is_dir() else (live / lost).unlink()
    with pytest.raises(Exception) as refused:
        LeRobotDatasetWrapper(f'{NS}/omx_f_a', root=str(live))
    assert spy.ASKED and spy.ASKED[0] == ('GET', f'/api/datasets/{NS}/omx_f_a/refs', False), (spy.ASKED, refused.value)
    assert not any(carried for *_, carried in spy.ASKED)
