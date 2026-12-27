#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Daten on datasets stored in generations, as on Windows (spec C, C5-05), through the real service.

``DatenService`` runs its real edit and download workers as processes against the fake hub, the sidecar's
``Library`` reads the results: every action leaves exactly one generation per dataset, sibling files under the
dataset's own name, and what the page is told is what is on the disk. Then what an ended worker leaves: Windows
has no cleaner process, the supervisor brings the dataset in line while its job still holds it, and never removes
the generation that became the dataset.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import time
import types

import pytest

pytest.importorskip('huggingface_hub')
pytest.importorskip('httpx')
pytest.importorskip('av')
pq = pytest.importorskip('pyarrow.parquet')

from daten_timeout import per_test_time_limit  # noqa: E402,F401
import generation_mode  # noqa: E402
from ntfs_like import NtfsLike  # noqa: E402
import test_daten_download_worker as D  # noqa: E402
from test_daten_download_worker import env, hub  # noqa: E402,F401 — fixtures
from physical_ai_server import record_rule, scene_provenance  # noqa: E402
from physical_ai_server.daten import library as L  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from test_v3_surgery_layout import build_dataset, build_real_dataset  # noqa: E402

# A job is a process of its own that imports LeRobot: 2.5 s on a workstation, about 6 s on GitHub's Windows runner
# (2026-12-24), up to 90 s under an emulated Windows, and there once past 120 s beside a busy Mac.
JOB_BOUND_S = 600.0
TEST_TIMEOUT_S = JOB_BOUND_S + 300.0                  # the first job that hangs ends its test
NS_NAME = 'lena-schmidt'


@pytest.fixture(autouse=True)
def generations(monkeypatch):
    off = generation_mode.on()
    monkeypatch.setattr(D, 'with_path', __import__('child_path').with_path)
    yield
    off()


@pytest.fixture()
def service(hub, monkeypatch):  # noqa: F811
    """The node's service on ``hub.root``, its workers real processes with the root the station hands them."""
    for k, v in D.child_env(hub, EDUBOTICS_DATA_ROOT=hub.root).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'd2_dl_wrapper')
    svc = D._service(hub)
    svc._account_resolver = lambda: {NS_NAME}
    svc._namespace_reader = lambda: {NS_NAME}
    svc._name_rule = lambda name: name
    yield svc


def do(svc, action, **args):
    out = svc.command(action, json.dumps(args))
    assert out['success'], out
    job_id = out['result']['job_id']
    deadline = time.monotonic() + JOB_BOUND_S
    while time.monotonic() < deadline:
        job = next(j for j in svc.state_payload()['jobs'] if j['job_id'] == job_id)
        if job['state'] != 'running':
            return job
        time.sleep(0.05)
    raise AssertionError(f'{action} did not end')


def library(hub, tmp_path):  # noqa: F811
    return {e['name']: e for e in L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips').scan([NS_NAME])}


def dataset(hub, name='omx_f_a'):  # noqa: F811
    return hub.root / NS_NAME / name


G1, G2 = 'gen-00000001', 'gen-00000002'


def building(ds):
    """Is the build of a worker under way: its folder, marked, with something in it?"""
    return any(D._holds_entries(P.generation_dir(ds, name)) for name in P.read_layout(ds).marked)


def layout(hub):  # noqa: F811
    """The namespace folder judged: ``{dataset: its one generation}``; no other file or folder than a dataset may
    have, each under the dataset's own name."""
    ns, out = hub.root / NS_NAME, {}
    for name in sorted(os.listdir(ns)):
        if (ns / name).is_dir():
            inside = sorted(os.listdir(ns / name))
            assert inside == ['current', P.read_layout(ns / name).live], f'{name}: {inside}'
            out[name] = P.read_layout(ns / name).live
    for name in os.listdir(ns):
        base = re.sub(r'(\.sync\.json|\.lock)$', '', name).lstrip('.')
        assert base in out or name.endswith('.lock'), f'{name}: {os.listdir(ns)}'
    return out


def test_every_edit_leaves_one_generation_and_the_page_sees_it(service, hub, tmp_path):  # noqa: F811
    pytest.importorskip('lerobot')
    build_real_dataset(P.live_dir(dataset(hub)), sessions=((12, 13, 12),))
    a = f'{NS_NAME}/omx_f_a'
    before = library(hub, tmp_path)['omx_f_a']
    assert (before['state'], before['total_episodes']) == ('ok', 3)
    first = P.read_layout(dataset(hub)).live

    assert do(service, 'edit', op='delete', dataset=a, meta_digest=before['meta_digest'],
              episodes=[1])['state'] == 'done'
    now = library(hub, tmp_path)
    assert now['omx_f_a']['total_episodes'] == 2 and now['omx_f_a']['meta_digest'] != before['meta_digest']
    second = layout(hub)['omx_f_a']
    assert layout(hub) == {'omx_f_a': second} and second != first

    split = do(service, 'edit', op='split', dataset=a, meta_digest=now['omx_f_a']['meta_digest'], episodes=[0],
               new_name='teil', owner_ns=NS_NAME)
    assert (split['state'], split['kept'], split['moved']) == ('done', 1, 1), split
    now = library(hub, tmp_path)
    assert {n: e['total_episodes'] for n, e in now.items()} == {'omx_f_a': 1, 'omx_f_teil': 1}
    assert now['omx_f_teil']['display_name'] == 'teil' and set(layout(hub)) == {'omx_f_a', 'omx_f_teil'}
    halves = layout(hub)
    assert halves['omx_f_a'] not in (first, second)

    merge = do(service, 'edit', op='merge', new_name='alles', owner_ns=NS_NAME, datasets=[
        {'id': f'{NS_NAME}/{n}', 'meta_digest': now[n]['meta_digest']} for n in ('omx_f_a', 'omx_f_teil')])
    assert (merge['state'], merge['episodes']) == ('done', 2), merge
    assert layout(hub) == {**halves, 'omx_f_alles': P.live_dir(dataset(hub, 'omx_f_alles')).name}
    exists = service.command('edit', json.dumps({
        'op': 'split', 'dataset': f'{NS_NAME}/omx_f_alles', 'episodes': [0], 'new_name': 'teil', 'owner_ns': NS_NAME,
        'meta_digest': library(hub, tmp_path)['omx_f_alles']['meta_digest']}))
    assert exists['code'] == 'exists'

    gone = do(service, 'delete_dataset', dataset=f'{NS_NAME}/omx_f_teil',
              meta_digest=now['omx_f_teil']['meta_digest'])
    assert gone['state'] == 'done' and set(layout(hub)) == {'omx_f_a', 'omx_f_alles'}
    assert set(library(hub, tmp_path)) == {'omx_f_a', 'omx_f_alles'}


def _two_versions(service, hub, tmp_path):  # noqa: F811
    """One here, one online, and a worker that says of every upload that it went well; ``(head, what was sent)``."""
    base = build_real_dataset(tmp_path / 'src' / 'omx_f_a', sessions=((12, 13),))
    head = hub.FS.put_tree(f'{NS_NAME}/omx_f_a', base, private=False, title='seed')
    build_real_dataset(P.live_dir(dataset(hub)), sessions=((12,),), seed=7)
    sent = []
    worker = types.SimpleNamespace(is_alive=lambda: True, is_busy=lambda: False, is_processing=False)

    def send(request):
        sent.append(dict(request, episodes=S.meta_digest(P.live_dir(request['local_dir']))))
        threading.Timer(0.1, service.on_hf_status, [{'status': 'Success', 'operation': 'upload',
                                                     'repo_id': request['repo_id']}]).start()
        return True
    worker.send_request = send
    service.node.hf_api_worker = worker
    return head, sent


def test_keep_both_uploads_the_generation_it_made(service, hub, tmp_path):  # noqa: F811
    pytest.importorskip('lerobot')
    head, sent = _two_versions(service, hub, tmp_path)
    entry, own = library(hub, tmp_path)['omx_f_a'], P.live_dir(dataset(hub)).name
    job = do(service, 'keep_both', dataset=f'{NS_NAME}/omx_f_a', expected_hub_sha=head,
             meta_digest=entry['meta_digest'])
    assert (job['state'], job['episodes']) == ('done', 3), job
    assert layout(hub)['omx_f_a'] != own
    assert [r['local_dir'] for r in sent] == [str(dataset(hub).resolve())]
    assert sent[0]['episodes'] == library(hub, tmp_path)['omx_f_a']['meta_digest']


@pytest.mark.parametrize('for_s', [0.05, None], ids=['for a moment', 'for good'])
@pytest.mark.parametrize('read', [1, 2], ids=['before the merge', 'after the merge'])
def test_keep_both_beside_a_record_another_program_holds(service, hub, tmp_path, monkeypatch, read, for_s):  # noqa: F811
    """The job has one try, for its thread had no patience: held for 50 ms after the merge, nothing was uploaded, and the page
    said that nothing had been changed (2026-12-24)."""
    pytest.importorskip('lerobot')
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.5)
    head, sent = _two_versions(service, hub, tmp_path)
    before = library(hub, tmp_path)['omx_f_a']
    disk, real, reads = NtfsLike(shut=[S.record_path(dataset(hub))], for_s=for_s), S.own_record, []

    def own_record(path, repo_id):
        if threading.current_thread() is not threading.main_thread():
            reads.append(path)
            if len(reads) == read:
                with disk:
                    return real(path, repo_id)
        return real(path, repo_id)
    monkeypatch.setattr(NS.S, 'own_record', own_record)
    job = do(service, 'keep_both', dataset=f'{NS_NAME}/omx_f_a', expected_hub_sha=head, meta_digest=before['meta_digest'])
    now = library(hub, tmp_path)['omx_f_a']
    assert disk.refused, 'nobody was refused'
    if for_s:
        assert (job['state'], now['total_episodes'], len(sent)) == ('done', 3, 1), job
    else:
        looked = NS.T.UNCHANGED_DE if read == 1 else NS.T.MERGED_NOT_UPLOADED_DE
        assert (job['state'], len(sent), now['total_episodes']) == ('failed', 0, 1 if read == 1 else 3)
        assert job['message'].endswith(looked) and (now['meta_digest'] == before['meta_digest']) is (read == 1), job


def test_an_interrupted_recording_is_judged_and_a_start_writes_the_missing_pointers(service, hub):  # noqa: F811
    pytest.importorskip('lerobot')
    build_real_dataset(P.generation_dir(dataset(hub), G1), sessions=((12, 13),))
    S.session_marker_path(dataset(hub)).write_text('{}', encoding='utf-8')
    assert service.recover_all() == [(f'{NS_NAME}/omx_f_a', 'recovered'), (f'{NS_NAME}/omx_f_a', 'intact')]
    assert not S.session_marker_path(dataset(hub)).exists() and layout(hub) == {'omx_f_a': G1}


def test_a_start_clears_a_split_that_only_left_its_sign(service, hub):  # noqa: F811
    """The last step of a split is its sign's removal: both datasets stand, and nothing else tells of it."""
    ds = _local(hub)
    sign = P.part_path(ds, G1)
    S.write_json_atomic(sign, {'of': f'{NS_NAME}/omx_f_b', 'generation': G2})
    assert HS.leftover_datasets(ds.parent) == {'omx_f_a'}
    service.recover_all()
    assert not sign.exists() and layout(hub) == {'omx_f_a': G1}


def _is_case_blind(folder):
    (folder / 'Case').mkdir()
    return (folder / 'case').exists()


def test_a_recording_in_another_spelling_holds_the_dataset(service, hub, tmp_path):  # noqa: F811
    """On Windows „Wuerfel" and „wuerfel" are one folder: the recorder was in it while an edit removed it."""
    ds = build_dataset(P.live_dir(dataset(hub, 'omx_f_Wuerfel')), lengths=(20,)).parent
    typed = dataset(hub, 'omx_f_wuerfel')
    service.node.on_recording = True
    service.node.data_manager = types.SimpleNamespace(_save_path=typed)
    assert service.busy_kind(ds) == service.busy_kind(typed) == 'record'
    if _is_case_blind(tmp_path):
        assert service.state_payload()['busy'] == [{'id': f'{NS_NAME}/omx_f_Wuerfel', 'kind': 'record'}]
        assert service.path_of(f'{NS_NAME}/OMX_f_wuerfel') == ds.resolve()
        digest = S.meta_digest(P.live_dir(ds))
        for name in ('omx_f_Wuerfel', 'omx_f_wuerfel'):
            refused = service.command('delete_dataset', json.dumps({'dataset': f'{NS_NAME}/{name}',
                                                                    'meta_digest': digest}))
            assert refused['code'] == 'busy_record', refused
        assert [e['id'] for e in L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'c').scan([NS_NAME])] == [
            f'{NS_NAME}/omx_f_Wuerfel']


def test_a_pointer_that_cannot_be_read_is_never_a_missing_dataset(service, hub, tmp_path, monkeypatch):  # noqa: F811
    ds = _local(hub)
    assert NS.COMMAND_WAIT_S == 1.0
    monkeypatch.setattr(NS, 'COMMAND_WAIT_S', 0.1)
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 0.1)
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    with NtfsLike(shut=[P.pointer_path(ds)]):
        refused = service.command('delete_dataset', json.dumps({'dataset': f'{NS_NAME}/omx_f_a', 'meta_digest': 'x'}))
        assert (refused['code'], refused['message']) == ('internal', NS.T.DATASET_FILE_BUSY_DE)
        links = service.command('link', json.dumps({'datasets': [f'{NS_NAME}/omx_f_a', f'{NS_NAME}/omx_f_no']}))
        assert list(links['result']['tokens']) == [f'{NS_NAME}/omx_f_a'] and links['result']['missing'] == [
            f'{NS_NAME}/omx_f_no']
        assert sidecar.scan([NS_NAME]) == [UNREADABLE]
        with pytest.raises(L.LibraryError) as overloaded:               # one dataset asked for: 503 with Retry-After
            sidecar.summary(f'{NS_NAME}/omx_f_a')
        assert overloaded.value.code == 'overloaded'
    with NtfsLike(shut=[S.record_path(ds)]):
        assert sidecar.scan([NS_NAME]) == [UNREADABLE]
    assert [(e['id'], e['state']) for e in sidecar.scan([NS_NAME])] == [(f'{NS_NAME}/omx_f_a', 'ok')]


UNREADABLE = {'id': f'{NS_NAME}/omx_f_a', 'ns': NS_NAME, 'name': 'omx_f_a', 'state': 'unreadable'}


def test_a_dataset_nobody_can_read_takes_no_other_one_away(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """One pointer the account may never read, and the page showed no dataset at all; at the start no interrupted
    recording was judged any more, the healthy ones included."""
    _local(hub)
    for name in ('omx_f_b', 'omx_f_c'):
        build_dataset(P.live_dir(dataset(hub, name)), lengths=(20,))
    for name in ('omx_f_a', 'omx_f_c'):
        S.session_marker_path(dataset(hub, name)).write_text('{}', encoding='utf-8')
    monkeypatch.setattr(L, 'LIST_WAIT_S', 0.05)
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 0.05)
    judged = []
    monkeypatch.setattr(service, '_judge_interrupted', lambda path: judged.append(path.name))
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    with NtfsLike(shut=[P.pointer_path(dataset(hub))]):
        local = sidecar.scan([NS_NAME])
        assert [(e['name'], e['state']) for e in local] == [
            ('omx_f_a', 'unreadable'), ('omx_f_b', 'ok'), ('omx_f_c', 'in_session')] and local[0] == UNREADABLE
        listed = {e['id']: {'id': e['id'], 'head': 'h'} for e in local}
        sync = L.sync_map(sidecar, local, {}, listed)
        assert sidecar.records(local).keys() == {f'{NS_NAME}/omx_f_b', f'{NS_NAME}/omx_f_c'}
        service.recover_all()
        assert judged == ['omx_f_c']
        # What an older page would offer for a state it does not know: the robot refuses it by itself.
        for request, code in (({}, 'invalid'), ({'meta_digest': ''}, 'invalid'), ({'meta_digest': 'x'}, 'internal')):
            out = service.command('delete_dataset', json.dumps({'dataset': f'{NS_NAME}/omx_f_a', **request}))
            assert (out['success'], out['code']) == (False, code), out
        assert out['message'] == NS.T.DATASET_FILE_BUSY_DE and dataset(hub).is_dir()
    assert sync[f'{NS_NAME}/omx_f_a'] == {'state': 'unknown', 'reason': 'not_asked', 'head': None}, \
        'never „only online“: that card offers a download over it'
    assert [e['state'] for e in sidecar.scan([NS_NAME])] == ['in_session', 'ok', 'in_session']


@pytest.mark.parametrize('stamp, key, value', [
    ('edubotics_record_rule.json', 'record_rule', 'grid'),
    ('edubotics_scene_camera.json', 'scene_camera_profile', 'tower_v1')])
def test_a_card_never_keeps_a_guess_about_a_held_stamp(hub, tmp_path, monkeypatch, stamp, key, value):  # noqa: F811
    """It read „unbekannt“, and the library remembered that until the dataset changed: no merge took it any more."""
    ds = _local(hub)
    record_rule.write_stamp(P.live_dir(ds), 'grid')
    scene_provenance.write_stamp(P.live_dir(ds), '3efca10f3a05', 'windows')
    monkeypatch.setattr(L, 'LIST_WAIT_S', 0.05)
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    sidecar.meta_digest(P.live_dir(ds))                 # which reads the stamp too: the scanner comes right after it
    with NtfsLike(shut=[P.live_dir(ds) / 'meta' / stamp]):
        assert sidecar.scan([NS_NAME]) == [UNREADABLE]
    assert [(e['state'], e[key]) for e in sidecar.scan([NS_NAME])] == [('ok', value)]


def test_a_damaged_data_file_costs_the_summary_only_its_size(tmp_path):
    """Held is asked again; damaged is an answer, and the episodes are still shown."""
    ds = tmp_path / NS_NAME / 'omx_f_a'
    build_dataset(ds, lengths=(20, 21))
    sidecar = L.Library(root=tmp_path, clip_tmp_dir=tmp_path / 'clips')
    sidecar.hints(f'{NS_NAME}/omx_f_a', S.meta_digest(P.live_dir(ds)))         # the list has them by now
    next((ds / 'data').rglob('*.parquet')).write_bytes(b'no footer')
    told = sidecar.summary(f'{NS_NAME}/omx_f_a')
    assert [(e['i'], e['length'], e['bytes']['data_estimate']) for e in told['episodes']] == [(0, 20, 0), (1, 21, 0)]


def test_a_decision_over_a_held_file_is_asked_again(hub, tmp_path, monkeypatch):  # noqa: F811
    """The page's „Hochladen“ dialog: 503, which it asks again for, and never 500 or a state somebody guessed."""
    ds = _local(hub)
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 0.05)
    view = {'state': 'present', 'head': 'h' * 40, 'complete': True, 'trees': {}, 'files': dict}
    with NtfsLike(shut=[P.live_dir(ds) / 'meta' / 'info.json']), pytest.raises(L.LibraryError) as held:
        sidecar.decide(P.live_dir(ds), {'hub_sha': 'old', 'local_digest': 'other'}, view)
    assert held.value.code == 'overloaded'

    def no_net(*a):
        raise ConnectionResetError(104, 'reset')
    monkeypatch.setattr(S, 'decide', no_net)
    with pytest.raises(ConnectionResetError):
        sidecar.decide(P.live_dir(ds), {}, view)


def test_a_list_waits_a_moment_for_each_dataset_and_never_for_all(hub, tmp_path, monkeypatch):  # noqa: F811
    for name in ('omx_f_a', 'omx_f_b', 'omx_f_c'):
        build_dataset(P.live_dir(dataset(hub, name)), lengths=(20,))
        HS.recover(dataset(hub, name))
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    assert L.LIST_WAIT_S == 0.5
    with NtfsLike(shut=[P.pointer_path(dataset(hub, 'omx_f_b'))], for_s=0.2):
        assert [e['state'] for e in sidecar.scan([NS_NAME])] == ['ok'] * 3, 'a scanner is gone in a moment'
    began = time.monotonic()
    with NtfsLike(shut=[P.pointer_path(dataset(hub, n)) for n in ('omx_f_a', 'omx_f_b', 'omx_f_c')]):
        assert [e['state'] for e in sidecar.scan([NS_NAME])] == ['unreadable'] * 3
    assert 1.4 < time.monotonic() - began < 5.0


# ── a file another program holds is no verdict about a dataset ────────────────

def _second_session(ds):
    """Its last episode's row in a file of its own, as a resumed session leaves it; answers that file."""
    first = next((P.live_dir(ds) / 'meta' / 'episodes').rglob('*.parquet'))
    rows = pq.read_table(first)
    newest = first.with_name('file-001.parquet')
    pq.write_table(rows.slice(rows.num_rows - 1), newest)
    pq.write_table(rows.slice(0, rows.num_rows - 1), first)
    return newest


@pytest.fixture()
def hold(monkeypatch):
    """The files another program has open and shares with nobody, for pyarrow and PyAV, which open files themselves
    (``NtfsLike`` holds Python's own ``open``); with ``for_s`` until that long after the first refusal."""
    class Held(list):
        for_s = began = None

        def refuses(self, path):
            if self.for_s is not None and self.began is not None and time.monotonic() - self.began >= self.for_s:
                return False
            if not any(os.path.exists(one) and os.path.samefile(path, one) for one in self):
                return False
            self.began = self.began or time.monotonic()
            return True
    held = Held()

    def refusing(real):
        def read(path, *a, **k):
            if isinstance(path, (str, os.PathLike)) and os.path.exists(path) and held.refuses(path):
                raise PermissionError(13, 'Permission denied', str(path))
            return real(path, *a, **k)
        return read
    monkeypatch.setattr(pq, 'read_table', refusing(pq.read_table))
    monkeypatch.setattr(V.av, 'open', refusing(V.av.open))
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 0.1)
    return held


def test_a_repair_never_drops_the_episodes_of_a_file_another_program_holds(tmp_path, hold):
    """„Reparieren“ rebuilds a dataset from every episode file it can read. The one the virus scanner held just then
    counted as damaged: its episodes went with the old content, and the job said „done“."""
    ds = tmp_path / NS_NAME / 'omx_f_a'
    build_dataset(ds, lengths=(20, 21, 22))
    newest = _second_session(ds)
    S.session_marker_path(ds).write_text('{}', encoding='utf-8')
    before = D.tree_digest(ds)
    hold.append(newest)
    refused = edit_worker.run_edit({'mode': 'repair', 'dataset_path': str(ds)}, root=str(tmp_path))
    assert not refused['success'] and refused['message'] == NS.T.DATASET_FILE_BUSY_DE, refused
    assert D.tree_digest(ds) == before and S.session_marker_path(ds).exists()
    hold.clear()
    newest.write_bytes(newest.read_bytes()[:-200])                      # really damaged: the hard end's file
    assert [V.Source(ds, salvage=True).skipped, len(V.salvage(ds).episodes)] == [
        ['meta/episodes/chunk-000/file-001.parquet'], 2]


@pytest.mark.parametrize('what', ['meta/info.json', 'meta/tasks.parquet', 'meta/episodes/**/*.parquet',
                                  'data/**/*.parquet', 'videos/**/*.mp4'])
def test_the_engine_never_judges_a_dataset_by_a_file_that_is_held(tmp_path, hold, what):
    """The gate of every upload, Start and repair, and the salvage, each held to every file it opens."""
    ds = tmp_path / NS_NAME / 'omx_f_a'
    build_dataset(ds, lengths=(20, 21))
    hold.append(next(ds.glob(what)))
    with NtfsLike(shut=hold):
        with pytest.raises(PermissionError):
            V.integrity(ds)
        if what.startswith('meta'):                                     # what a salvage decides by
            with pytest.raises(PermissionError):
                V.salvage(ds)
        if what.startswith('data'):                                     # what an edit copies from
            with pytest.raises(PermissionError):
                V.Source(ds).data_rows(0)


@pytest.mark.parametrize('what', ['info.json', 'the episodes', 'meta'])
def test_a_dataset_whose_files_are_held_is_never_called_incomplete(service, hub, tmp_path, hold, what):  # noqa: F811
    """„Dieser Datensatz ist unvollständig … Du kannst ihn ganz löschen“ would be said of a whole one, and the
    sidecar remembered it until its next start."""
    ds = _local(hub)
    root = P.live_dir(ds)
    held = {'info.json': root / 'meta' / 'info.json', 'meta': root / 'meta' / 'tasks.parquet',
            'the episodes': next((root / 'meta' / 'episodes').rglob('*.parquet'))}[what]
    sidecar = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    digest = sidecar.meta_digest(root)
    hold.append(held)
    with NtfsLike(shut=[held]):
        if what != 'meta':
            sidecar.meta_digest = lambda folder: digest                 # it was read just before the program came
        assert sidecar.scan([NS_NAME]) == [UNREADABLE]
        for action, args in (('delete_dataset', {}), ('edit', {'op': 'delete', 'episodes': [0]})):
            out = service.command(action, json.dumps({'dataset': f'{NS_NAME}/omx_f_a', 'meta_digest': digest, **args}))
            assert (out['code'], out['message']) == ('internal', NS.T.DATASET_FILE_BUSY_DE), (action, out)
    hold.clear()
    assert [e['state'] for e in sidecar.scan([NS_NAME])] == ['ok']


EDITS = {'delete': {'mode': 'delete', 'delete_episode_num': [0]},
         'split': {'mode': 'split', 'episodes': [0], 'new_name': 'teil'},
         'merge': {'mode': 'merge'}}
FILES_OF_A_DATASET = (
    'meta/info.json', 'meta/tasks.parquet', 'meta/stats.json', 'meta/edubotics_record_rule.json',
    'meta/edubotics_scene_camera.json', 'meta/episodes/**/*.parquet', 'data/**/*.parquet', 'videos/**/*.mp4',
    '../current', '../../omx_f_a.sync.json')


@pytest.mark.parametrize('op', EDITS)
@pytest.mark.parametrize('name', FILES_OF_A_DATASET)
def test_a_file_held_for_a_moment_costs_an_edit_only_the_moment(tmp_path, monkeypatch, hold, op, name):
    """Every file of a real dataset, one by one, through the real engine: held for a moment the edit is done; held for
    good it is refused in the words that name the cause, and no byte of the dataset has changed."""
    pytest.importorskip('lerobot')
    ns = tmp_path / NS_NAME
    ds, other = ns / 'omx_f_a', ns / 'omx_f_b'
    for one in (ds, other)[:2 if op == 'merge' else 1]:
        build_real_dataset(P.generation_dir(one, G1), sessions=((5, 6),))
        record_rule.write_stamp(P.generation_dir(one, G1), 'grid')
        scene_provenance.write_stamp(P.generation_dir(one, G1), '3efca10f3a05', 'windows')
        HS.point_to(one, G1)
        S.write_record(one, {'v': 1, 'repo_id': S.folder_id(one)})
    paths = {'delete': {'delete_dataset_path': str(ds)},
             'split': {'dataset_path': str(ds), 'new_path': str(ns / 'omx_f_teil')},
             'merge': {'merge_dataset_list': [str(ds), str(other)], 'output_path': str(ns / 'omx_f_gesamt')}}[op]
    file = next((ds / G1).glob(name)) if '..' not in name else (ds / G1 / name).resolve()

    def run(for_s):
        hold[:], hold.for_s, hold.began = [file], for_s, None
        with NtfsLike(shut=[file], for_s=for_s) as disk, HS.PC.patience(HS.PC.ACTION_WAIT_S):
            result = edit_worker.run_edit({**EDITS[op], **paths}, root=str(tmp_path))
        hold.clear()
        return result, bool(disk.refused) or hold.began is not None
    before = D.tree_digest(ns)
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 0.3)
    result, met = run(None)
    needs_it = met and not result['success']
    if needs_it:
        assert result['message'] == NS.T.DATASET_FILE_BUSY_DE, (name, result)
        assert {k: v for k, v in D.tree_digest(ns).items() if not k.endswith('.lock')} == {
            k: v for k, v in before.items() if not k.endswith('.lock')}, f'{name}: changed by a refused {op}'
    else:
        # Nobody reads it: an edit counts its own from the episodes, and a held one goes later.
        assert name == 'meta/stats.json', f'{op} never read {name}'
        return
    monkeypatch.setattr(HS.PC, 'REPLACE_RETRY_S', 5.0)
    result, met = run(0.25)
    assert result['success'] and met, (name, result)


@pytest.fixture()
def unlistable(monkeypatch):
    """The folders nobody may list now. ``Path.rglob`` passes over one in silence."""
    shut, scandir, listdir = [], os.scandir, os.listdir

    def refusing(real):
        def lists(path='.'):
            if any(str(path) == str(one) for one in shut):
                raise PermissionError(13, 'Permission denied', str(path))
            return real(path)
        return lists
    monkeypatch.setattr(os, 'scandir', refusing(scandir))
    monkeypatch.setattr(os, 'listdir', refusing(listdir))
    return shut


def test_a_folder_nobody_can_list_is_never_taken_for_an_empty_one(tmp_path, unlistable):
    """Its files were „gone“: an upload deleted them on Hugging Face, a digest and a manifest left them out, and the
    page called the dataset incomplete."""
    ds = tmp_path / NS_NAME / 'omx_f_a'
    build_dataset(ds, lengths=(20, 21))
    hub_files = {p.relative_to(ds).as_posix(): {} for p in ds.rglob('*') if p.is_file()}
    assert HS._local_ops(ds, hub_files)[1] == []
    readers = {
        'the upload': lambda: HS._local_ops(ds, hub_files), 'the manifest': lambda: S.files_manifest(ds),
        'the content decision': lambda: S.local_files(ds), 'the snapshot': lambda: HS.sync_snapshot(ds)}
    for folder, more in ((next((ds / 'videos').glob('*/*')), {}),
                         (next((ds / 'data').glob('*')), {'the gate': lambda: V.integrity(ds)}),
                         (next((ds / 'meta' / 'episodes').glob('*')), {
                             'the version': lambda: S.meta_digest(ds), 'the state': lambda: L.dataset_state(ds),
                             'the engine': lambda: V.Source(ds), 'a repair': lambda: V.salvage(ds)})):
        unlistable[:] = [folder]
        for what, read in {**readers, **more}.items():
            with pytest.raises(PermissionError):
                read()
                pytest.fail(f'{what} did not see that {folder.relative_to(ds)} cannot be listed')
    unlistable.clear()
    assert L.dataset_state(ds) == 'ok' and HS._local_ops(ds, hub_files)[1] == []


def test_a_download_whose_files_are_held_is_not_called_damaged(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """„Der Datensatz auf Hugging Face ist beschädigt“ was said of a whole one."""
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setitem(WRAPS, 'held_check', '''
        import runpy
        import pyarrow.parquet as pq
        from physical_ai_server.utils import platform_compat as PC
        PC.REPLACE_RETRY_S = 0.1
        def held(path, *a, **k):
            raise PermissionError(13, 'Permission denied', str(path))
        pq.read_table = held
        runpy.run_module('d2_dl_wrapper', run_name='__main__')
    ''')
    assert download(service, hub, monkeypatch, 'held_check', 'new', head) == {'ok': False, 'code': 'file_busy'}


# ── an edit worker that ends without a result ─────────────────────────────────

STANDS_STILL = '''
import os, sys, time
from physical_ai_server.data_processing import hub_sync as H
replace = H.PC.replace_with_retry
def stop(src, dst):
    if dst.name == 'current' and dst.parent.name == os.environ['BEFORE'] and src.suffix == '.incomplete':
        print('standing', flush=True)
        time.sleep(3600)
    replace(src, dst)
H.PC.replace_with_retry = stop
from physical_ai_server.data_processing import edit_worker
sys.exit(edit_worker.main())
'''


def test_a_split_whose_worker_was_killed_is_taken_back_at_once(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """It stood between the split's two swaps. The job itself brings both datasets in line while it still holds them."""
    pytest.importorskip('lerobot')
    build_real_dataset(P.generation_dir(dataset(hub), G1), sessions=((12, 13, 12),))
    HS.recover(dataset(hub))
    before = library(hub, tmp_path)['omx_f_a']
    monkeypatch.setenv('BEFORE', 'omx_f_a')
    started, killed, shown = [], [], []

    def popen(cmd, **k):
        argv = [sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(STANDS_STILL, D.PKG_PARENT)]
        started.append(subprocess.Popen(argv, **k))
        return started[-1]
    service._popen = popen

    def kill_when_between():
        part = dataset(hub, 'omx_f_teil')
        while not P.pointer_path(part).exists():
            time.sleep(0.02)
        time.sleep(0.3)
        shown.append(set(library(hub, tmp_path)))
        killed.append(service.busy_kind(dataset(hub)))
        service._kill(started[0])
    threading.Thread(target=kill_when_between, daemon=True).start()
    job = do(service, 'edit', op='split', dataset=f'{NS_NAME}/omx_f_a', meta_digest=before['meta_digest'], episodes=[0],
             new_name='teil', owner_ns=NS_NAME)
    assert job['state'] == 'failed' and killed == ['edit'], job
    assert shown == [{'omx_f_a'}], 'the page saw the moved episode twice'
    assert layout(hub) == {'omx_f_a': G1}, 'before the lease went: nothing is left for the next start'
    assert library(hub, tmp_path)['omx_f_a']['meta_digest'] == before['meta_digest']


@pytest.mark.parametrize('ids', [None, [f'{NS_NAME}/omx_f_a', f'{NS_NAME}/omx_f_teil']])
def test_a_look_during_the_split_never_shows_an_episode_twice(service, hub, tmp_path, monkeypatch, ids):  # noqa: F811
    """The old dataset is read, then the split is made, then the new one would be read: a page kept both, and what the
    student then took out of the new one was in the old one no more."""
    ds, part = _local(hub), dataset(hub, 'omx_f_teil')
    build_dataset(P.generation_dir(part, G2), lengths=(20,))
    S.write_json_atomic(P.part_path(part, G2), {'of': S.folder_id(ds), 'generation': G1})
    HS.point_to(part, G2)
    entry = L.Library.entry

    def then_it_is_made(self, dataset_id):
        out = entry(self, dataset_id)
        HS.point_to(ds, 'gen-0000000f')
        return out
    look = L.Library(root=hub.root, clip_tmp_dir=tmp_path / 'clips')
    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(L.Library, 'entry', then_it_is_made)
        assert [e['name'] for e in look.scan([NS_NAME], ids)] == ['omx_f_a']
    assert 'omx_f_teil' in {e['name'] for e in look.scan([NS_NAME], ids)}, 'with the next look'


DIES_BETWEEN = '''
import os, sys
from physical_ai_server.data_processing import edit_worker, hub_sync as H
swap_in, swapped = H.swap_in, []
def dies(*a, **k):
    if swapped:
        os._exit(9)
    swapped.append(swap_in(*a, **k))
H.swap_in = dies
sys.exit(edit_worker.main())
'''


def _takes(ds):
    live = P.live_dir(ds)
    source = V.Source(live) if live.is_dir() else None
    return [V.episode_identity(source, e) for e in range(len(source.episodes))] if source else []


@pytest.fixture()
def split_that_died(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """Take 3 was moved when the worker died between the split's two swaps, and nobody could settle it: not the job, whose
    lock a surviving process held, nor the app's next start."""
    pytest.importorskip('lerobot')
    ds, part = dataset(hub), dataset(hub, 'omx_f_teil')
    build_real_dataset(P.generation_dir(ds, G1), sessions=((12, 13, 14),))
    HS.recover(ds)
    before, stage_lock = _takes(ds), HS.stage_lock

    def held(path, *a):
        if Path(path) == part:
            raise BlockingIOError(11, 'the file is locked')
        return stage_lock(path, *a)
    with monkeypatch.context() as another_program:
        another_program.setattr(HS, 'stage_lock', held)
        another_program.setattr(service, '_popen', lambda cmd, **k: subprocess.Popen(
            [sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(DIES_BETWEEN, D.PKG_PARENT)], **k))
        job = do(service, 'edit', op='split', dataset=f'{NS_NAME}/omx_f_a', episodes=[2], new_name='teil',
                 meta_digest=library(hub, tmp_path)['omx_f_a']['meta_digest'], owner_ns=NS_NAME)
        service.recover_all()
    assert job['state'] == 'failed' and P.pointer_path(part).exists(), job
    shown = {n: (e['state'], e['total_episodes']) for n, e in library(hub, tmp_path).items()}
    assert shown == {'omx_f_a': ('ok', 3)} and _takes(ds) == before, 'no page shows take 3 twice'
    return ds, part


@pytest.mark.parametrize('next_step', ['a take is deleted', 'the online version is loaded', 'a Start loads a newer online version',
                                       'the split is asked for again', 'the new name is recorded under'])
def test_a_split_that_died_costs_no_take_whatever_comes_next(service, hub, tmp_path, split_that_died, next_step):  # noqa: F811
    """The page once showed both datasets, and whoever took the new one away, at the next start or before the next edit,
    took what the student had just deleted from the old one because he saw it in the new one."""
    ds, part = split_that_died
    before, seen = _takes(ds), library(hub, tmp_path)['omx_f_a']['meta_digest']
    edit = dict(dataset=f'{NS_NAME}/omx_f_a', meta_digest=seen)
    # The split said that nothing was changed. So the old dataset is his, with every take, and whatever he does to it he does to
    # all of them: he deletes one, or loads another version over them after a page that says what he loses, or a Start does it
    # because nothing was changed here. A half that came up afterwards would contradict both sentences (until 2026-12-25 it did).
    if next_step == 'a take is deleted':
        job = do(service, 'edit', op='delete', episodes=[2], **edit)
        want = {'omx_f_a': before[:2]}
    elif next_step == 'the split is asked for again':
        job = do(service, 'edit', op='split', episodes=[2], new_name='teil', owner_ns=NS_NAME, **edit)
        want = {'omx_f_a': before[:2], 'omx_f_teil': before[2:]}
    elif next_step == 'the new name is recorded under':
        HS.settle(part)                                                   # DataManager._folder_at_start
        build_dataset(P.live_dir(part), lengths=(20,))
        job, want = {'state': 'done'}, {'omx_f_a': before, 'omx_f_teil': _takes(part)}
    else:
        head, src = D.seed(hub, 'omx_f_a', tmp_path)
        repo, want = f'{NS_NAME}/omx_f_a', {'omx_f_a': _takes(src)}
        if next_step == 'the online version is loaded':
            job = do(service, 'download', repo_id=repo, target=repo, revision=head, mode='replace', meta_digest=seen)
        else:
            start = service.start_sync_download(repo, head, ds, D.hf_token_store.fingerprint(D.LENA))
            deadline = time.monotonic() + JOB_BOUND_S
            while start.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            job = {'state': 'done' if (start.poll() or {}).get('ok') else 'failed', 'said': start.poll()}
    assert job['state'] == 'done', job
    service.recover_all()
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == want


# ── the download, and what an ended worker leaves ─────────────────────────────

WRAPS = {
    # Another program has the files named in HELD open, as NTFS sees it.
    'held': '''
        import json, os, runpy
        from ntfs_like import NtfsLike
        NtfsLike(json.loads(os.environ['HELD'])).__enter__()
        runpy.run_module('d2_dl_wrapper', run_name='__main__')
    ''',
    # Windows: no claim on the tmp, so no cleaner process (download_worker._claim_tmp).
    'no_cleaner': '''
        import runpy
        from physical_ai_server.daten import download_worker as W
        W._claim_tmp = lambda tmp: None
        W.subprocess.Popen = None
        runpy.run_module('d2_dl_wrapper', run_name='__main__')
    ''',
    # The process stands still right after the pointer's replacement.
    'at_the_pointer': '''
        import runpy, time
        from physical_ai_server.data_processing import hub_sync as H
        replace = H.PC.replace_with_retry
        def stop(src, dst):
            replace(src, dst)
            if dst.name == 'current' and src.suffix == '.incomplete':
                time.sleep(3600)
        H.PC.replace_with_retry = stop
        runpy.run_module('d2_dl_wrapper', run_name='__main__')
    ''',
}


def download(service, hub, monkeypatch, wrap, mode, head, cancel_when=None):  # noqa: F811
    (hub.env.wrap / f'dl_{wrap}.py').write_text(textwrap.dedent(WRAPS[wrap]), encoding='utf-8')
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', f'dl_{wrap}')
    ds = dataset(hub)
    digest = S.meta_digest(P.live_dir(ds)) if mode == 'replace' else None
    process = NS.DownloadProcess(service, D.request(hub, f'{NS_NAME}/omx_f_a', ds, mode, head, meta_digest=digest))
    return D._kill_when(process, cancel_when) if cancel_when else process.run(threading.Event())


def _local(hub):  # noqa: F811
    ds = dataset(hub)
    build_dataset(P.generation_dir(ds, G1), lengths=(20,))
    HS.point_to(ds, G1)
    S.write_record(ds, {'v': 1, 'repo_id': f'{NS_NAME}/omx_f_a', 'hub_sha': 'old'})
    return ds


def test_a_download_replaces_a_dataset_whose_files_another_program_holds(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """This process is the other program (``open`` shares no deletion on Windows); elsewhere the worker is refused
    what NTFS would refuse it."""
    head, src = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    root = P.live_dir(ds)
    held = [str(next((root / 'data').rglob('*.parquet'))), str(next((root / 'videos').rglob('*.mp4')))]
    before = [Path(f).read_bytes() for f in held]
    monkeypatch.setenv('HELD', json.dumps(held))
    with open(held[0], 'rb') as parquet, open(held[1], 'rb') as video:
        r = download(service, hub, monkeypatch, 'held', 'replace', head)
        assert [parquet.read(), video.read()] == before
    assert r['ok'], r
    live = P.live_dir(ds)
    assert live.name != G1 and S.meta_digest(live) == S.meta_digest(src)
    assert S.read_record(ds)['hub_sha'] == head and all(Path(f).is_file() for f in held)
    service.recover_all()                                               # the program is gone at the next start
    assert layout(hub) == {'omx_f_a': live.name}


def test_a_pointer_another_program_holds_is_said_in_german(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    monkeypatch.setenv('HELD', json.dumps([str(P.pointer_path(ds))]))
    r = download(service, hub, monkeypatch, 'held', 'replace', head)
    assert r == {'ok': False, 'code': 'file_busy'}
    assert service._download_failure(r) == ('internal', NS.T.DATASET_FILE_BUSY_DE)
    assert S.read_record(ds)['hub_sha'] == 'old' and layout(hub) == {'omx_f_a': G1}


def test_a_worker_its_own_watch_ended_leaves_nothing_without_a_cleaner(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The student signed out: the half of a private dataset goes at once, removed by the supervisor."""
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    ns = hub.root / NS_NAME

    def sign_out():
        assert D._soon(lambda: building(dataset(hub)), D.WORKER_BOUND_S), 'its mark is there before its folder'
        hub.token_file.write_text(next(token for token in D.TOKENS if token != D.LENA), encoding='utf-8')
    threading.Thread(target=sign_out, daemon=True).start()
    r = download(service, hub, monkeypatch, 'no_cleaner', 'new', head)
    assert r == {'ok': False, 'code': 'token_changed'}
    assert sorted(os.listdir(ns)) == ['.omx_f_a.lock']


def _second_generation(hub):  # noqa: F811
    """The dataset after an edit whose old folder another program still holds: ``(dataset, the old digest)``."""
    ds = _local(hub)
    digest = S.meta_digest(P.live_dir(ds))
    build_dataset(P.generation_dir(ds, G2), lengths=(20, 21))
    HS.point_to(ds, G2)
    P.mark_path(ds, G1).touch()
    return ds, digest


def test_a_stage_never_acts_on_yesterdays_folder(service, hub, tmp_path):  # noqa: F811
    """The page's action was checked against the folder an edit replaced the moment before."""
    ds, old = _second_generation(hub)
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    r = D.run_worker(hub, D.request(hub, f'{NS_NAME}/omx_f_a', ds, 'replace', head, meta_digest=old))
    assert r == {'ok': False, 'code': 'stale'}
    job_id = service._new_job('delete_dataset', [f'{NS_NAME}/omx_f_a'], [])
    service._delete_job(job_id, ds, old, service._key(ds))
    assert next(j for j in service.state_payload()['jobs'] if j['job_id'] == job_id)['code'] == 'stale'
    assert P.read_layout(ds).live == G2 and len(S.local_files(P.live_dir(ds))) > 0


WHAT_AN_UPLOAD_TAKES = '''
import json, sitecustomize, sys
from huggingface_hub import HfApi
from physical_ai_server.data_processing import hub_sync as H
def files():
    return set(H.hub_view(HfApi(), sys.argv[2])["files"]())
before = files()
try:
    with H.PC.patience(0.3):
        H.upload(sys.argv[1], sys.argv[2], private=False)
    said = "uploaded"
except H.Refused as e:
    said = f"{e.code} {e.detail}"
except OSError as e:
    said = type(e).__name__
print(json.dumps([said, sorted(before - files())]))
'''


def _uploaded(hub, ds):  # noqa: F811
    """``[what it says, the files main no longer has]`` of an upload that decides by itself: nobody was shown the hub's
    state and said „Hier hochladen"."""
    code = D.with_path(WHAT_AN_UPLOAD_TAKES, hub.env.fakehub, D.PKG_PARENT)
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', code, str(ds), f'{NS_NAME}/omx_f_a'],
                         env=D.child_env(hub), capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert out.returncode == 0, out.stderr[-2500:]
    return json.loads(out.stdout.splitlines()[-1])


def _tear_the_last_take(folder):
    file = next((folder / 'data').rglob('*.parquet'))
    table = pq.read_table(file)
    pq.write_table(table.slice(0, table.num_rows - 1), file)               # its last frame


@pytest.mark.parametrize('then', ['it is repaired', 'the app starts', 'the split is asked for again', 'it is deleted',
                                  'its name was used again, and that one is deleted'])
def test_the_half_that_has_the_last_whole_copy_of_a_take_is_shown(service, hub, tmp_path, split_that_died, then):  # noqa: F811
    """THE rule (``hub_sync.undo_split``), asked before anything else happens: the half goes only when each of its takes stands
    whole in the old dataset. Here that one is torn in just the moved take: the start removed the half without asking, and so
    did a repair (2026-12-25). A deletion of the torn one does not mean the whole one."""
    ds, part = split_that_died
    before, seen = _takes(ds), library(hub, tmp_path)['omx_f_a']['meta_digest']
    _tear_the_last_take(P.live_dir(ds))
    old = {'omx_f_a': _takes(ds)}
    if then == 'it is repaired':
        assert E.repair_dataset_v3(str(ds))['left_out'] == [3]
        old = {'omx_f_a': before[:2]}
    elif then == 'the split is asked for again':
        job = do(service, 'edit', op='split', dataset=f'{NS_NAME}/omx_f_a', episodes=[0], new_name='teil', owner_ns=NS_NAME,
                 meta_digest=seen)
        assert (job['state'], job['code']) == ('failed', 'exists'), job
    elif then == 'it is deleted':
        assert do(service, 'delete_dataset', dataset=f'{NS_NAME}/omx_f_a', meta_digest=seen)['state'] == 'done'
        old = {}
    elif then == 'its name was used again, and that one is deleted':       # recorded while a process still held the name
        again = P.live_dir(part)
        build_dataset(again, lengths=(20,))
        HS.point_to(part, again.name)
        service.recover_all()
        assert _takes(part) != before[2:] and len(P.read_layout(part).folders) == 2, 'both are there'
        assert do(service, 'delete_dataset', dataset=f'{NS_NAME}/omx_f_teil',
                  meta_digest=library(hub, tmp_path)['omx_f_teil']['meta_digest'])['state'] == 'done'
    service.recover_all()
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == {**old, 'omx_f_teil': before[2:]}
    by_the_start = then in ('the app starts', 'its name was used again, and that one is deleted')
    assert service.back_at_boot == (['omx_f_teil'] if by_the_start else []), 'and the start says so'
    if 'used again' in then:
        assert HS.private_here(part, S.read_record(part)) == [0], 'its note went with the name: nobody may publish it unasked'


@pytest.mark.parametrize('new', ['two others are merged', 'another one is split', 'a copy is loaded', 'its own name is loaded'])
def test_nothing_new_takes_the_place_of_the_half(service, hub, tmp_path, split_that_died, new):  # noqa: F811
    """The half's name looks free on the page, and something else is asked for under it. The half has the last whole copy of a
    take, so whoever wants the name settles it first: the half is shown, and the name is taken. The old dataset has no part in
    any of these, or settling that one would have done it (``data_editor_v3._is_taken``, ``hub_sync.download``)."""
    ds, part = split_that_died
    before, others = _takes(ds), ('omx_f_b', 'omx_f_c')
    _tear_the_last_take(P.live_dir(ds))
    for seed, name in enumerate(others, 5):
        HS.point_to(dataset(hub, name), build_real_dataset(P.live_dir(dataset(hub, name)), sessions=((12, 13),), seed=seed).name)
    want = {**{name: _takes(dataset(hub, name)) for name in ('omx_f_a', *others)}, 'omx_f_teil': before[2:]}
    shown = library(hub, tmp_path)
    assert set(shown) == {'omx_f_a', *others}, 'the name looks free'
    if new == 'two others are merged':
        job = do(service, 'edit', op='merge', new_name='teil', owner_ns=NS_NAME, datasets=[
            {'id': f'{NS_NAME}/{name}', 'meta_digest': shown[name]['meta_digest']} for name in others])
    elif new == 'another one is split':
        job = do(service, 'edit', op='split', dataset=f'{NS_NAME}/omx_f_b', episodes=[0], new_name='teil', owner_ns=NS_NAME,
                 meta_digest=shown['omx_f_b']['meta_digest'])
    else:
        name, mode = ('omx_f_a', 'copy') if new == 'a copy is loaded' else ('omx_f_teil', 'new')
        head = D.seed(hub, name, tmp_path)[0]
        job = do(service, 'download', repo_id=f'{NS_NAME}/{name}', target=f'{NS_NAME}/omx_f_teil', revision=head, mode=mode)
    assert (job['state'], job['code']) == ('failed', 'exists'), job
    assert {name: _takes(dataset(hub, name)) for name in library(hub, tmp_path)} == want, 'the page right behind it'
    service.recover_all()
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == want, 'and the next start'


SETTLED_AND_DEAD = '''
import os, runpy, sys
from physical_ai_server.data_processing import edit_worker, hub_sync as H
undo = H.undo_splits_of
def dies(source, told=None):
    undo(source, told)
    os._exit(9)
H.undo_splits_of = dies
'''


@pytest.mark.parametrize('torn', [False, True], ids=['the old one is whole', 'the old one is torn'])
@pytest.mark.parametrize('way', ['a take is deleted', 'it is split again', 'it is merged', 'it is repaired', 'both versions are kept',
                                 'the online version is loaded', 'a Start loads a newer one', 'it is deleted'])
def test_who_dies_before_his_own_step_leaves_it_as_if_nobody_had_split(service, hub, tmp_path, monkeypatch, split_that_died,  # noqa: F811
                                                                       way, torn):
    ds, _ = split_that_died
    before, a = _takes(ds), f'{NS_NAME}/omx_f_a'
    if torn:
        _tear_the_last_take(P.live_dir(ds))
    want = {'omx_f_a': _takes(ds), **({'omx_f_teil': before[2:]} if torn else {})}
    if way == 'it is merged':
        HS.point_to(dataset(hub, 'omx_f_b'), build_real_dataset(P.live_dir(dataset(hub, 'omx_f_b')), sessions=((12,),), seed=5).name)
        want['omx_f_b'] = _takes(dataset(hub, 'omx_f_b'))
    if way == 'it is repaired':
        S.session_marker_path(ds).touch()
    head = D.seed(hub, 'omx_f_a', tmp_path)[0] if 'version' in way or 'newer' in way else None
    shown = library(hub, tmp_path)
    seen = dict(dataset=a, meta_digest=shown['omx_f_a']['meta_digest'])
    with monkeypatch.context() as dies:
        if head:
            (hub.env.wrap / 'dl_settled.py').write_text(
                SETTLED_AND_DEAD + "runpy.run_module('d2_dl_wrapper', run_name='__main__')\n", encoding='utf-8')
            dies.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'dl_settled')
        else:
            dies.setattr(service, '_popen', lambda cmd, **k: subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(
                SETTLED_AND_DEAD + 'sys.exit(edit_worker.main())', D.PKG_PARENT)], **k))
        if way == 'a take is deleted':
            job = do(service, 'edit', op='delete', episodes=[2], **seen)
        elif way == 'it is split again':
            job = do(service, 'edit', op='split', episodes=[0], new_name='teil', owner_ns=NS_NAME, **seen)
        elif way == 'it is merged':
            job = do(service, 'edit', op='merge', new_name='alles', owner_ns=NS_NAME, datasets=[
                {'id': f'{NS_NAME}/{name}', 'meta_digest': shown[name]['meta_digest']} for name in ('omx_f_a', 'omx_f_b')])
        elif way == 'it is repaired':
            job = do(service, 'repair', **seen)
        elif way == 'both versions are kept':
            job = do(service, 'keep_both', expected_hub_sha=head, **seen)
        elif way == 'the online version is loaded':
            job = do(service, 'download', repo_id=a, target=a, revision=head, mode='replace', meta_digest=seen['meta_digest'])
        elif way == 'a Start loads a newer one':
            start = service.start_sync_download(a, head, ds, D.hf_token_store.fingerprint(D.LENA))
            deadline = time.monotonic() + JOB_BOUND_S
            while start.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            job = {'state': 'failed' if start.poll() and not start.poll().get('ok') else start.poll()}
        else:
            def refused(_):
                raise PermissionError(13, 'another program holds the pointer')
            dies.setattr(HS, 'delete_dataset', refused)
            job = do(service, 'delete_dataset', **seen)
    assert job['state'] == 'failed', job
    assert {name: _takes(dataset(hub, name)) for name in library(hub, tmp_path)} == want, 'the page right behind it'
    service.recover_all()
    if way == 'it is repaired' and torn:
        S.session_marker_path(ds).unlink()                                # it stays for „Reparieren“
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == want, 'and the next start'


def test_a_download_tells_its_supervisor_that_the_question_goes_on(service, hub, tmp_path, monkeypatch, split_that_died):  # noqa: F811
    """Its supervisor ends a download that says nothing for two minutes. On a slow disk a large half takes longer than that, and
    each further try would have ended there again."""
    ds, _ = split_that_died
    head = D.seed(hub, 'omx_f_a', tmp_path)[0]
    (hub.env.wrap / 'dl_settled.py').write_text(SETTLED_AND_DEAD + "runpy.run_module('d2_dl_wrapper', run_name='__main__')\n",
                                                encoding='utf-8')
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'dl_settled')
    process = NS.DownloadProcess(service, D.request(hub, f'{NS_NAME}/omx_f_a', ds, 'replace', head,
                                                    meta_digest=S.meta_digest(P.live_dir(ds))))
    assert not process.run(threading.Event()).get('ok')
    assert process.verify_done == 1, 'one take, one word'


def test_who_waits_for_the_question_sees_that_something_is_going_on(service, hub, tmp_path, monkeypatch, split_that_died):  # noqa: F811
    """It reads both copies of the moved takes, seconds on a slow disk. The page's window stands from the first word of a worker,
    or from the job of a deletion."""
    ds, part = split_that_died
    other, told, asked = dataset(hub, 'omx_f_b'), [], []
    build_real_dataset(P.live_dir(other), sessions=((12,),), seed=5)

    def asks(source, told_=None):
        asked.append(list(told) or [(j['op'], j['state']) for j in service.state_payload()['jobs'] if j['state'] == 'running'])
        raise PermissionError(13, 'far enough')
    seen = dict(dataset=f'{NS_NAME}/omx_f_a', meta_digest=library(hub, tmp_path)['omx_f_a']['meta_digest'])
    monkeypatch.setattr(HS, 'undo_splits_of', asks)
    for edit, args in ((E.delete_episodes_v3, (str(ds), [0])), (E.split_episodes_v3, (str(ds), [0], str(part))),
                       (E.merge_datasets_v3, ([str(ds), str(other)], str(dataset(hub, 'omx_f_alles')))),
                       (E.repair_dataset_v3, (str(ds),)), (E.union_episodes_v3, (str(ds), str(other), None))):
        told.clear()
        with pytest.raises((E.DataEditError, PermissionError)):
            edit(*args, progress=lambda *step: told.append(step))
    assert asked == [[('prepare', 0, 1)]] * 5
    told.clear()
    monkeypatch.setattr(HS, 'delete_dataset', lambda path: None)
    do(service, 'delete_dataset', **seen)
    assert asked[5:] == [[('delete_dataset', 'running')]]


def test_a_torn_take_of_the_half_is_no_copy_to_keep(service, hub, split_that_died):  # noqa: F811
    """„Whole“ is one question (``v3_surgery.is_whole``): what „Reparieren“ would leave out is not shown for its own sake."""
    ds, part = split_that_died
    before = _takes(ds)
    half = P.generation_dir(part, next(iter(P.read_layout(part).folders)))
    _tear_the_last_take(half)
    service.recover_all()
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == {'omx_f_a': before}


@pytest.mark.parametrize('all_of_it', [True, False])
def test_what_the_student_deletes_where_he_sees_it_stays_deleted(service, hub, tmp_path, split_that_died, all_of_it):  # noqa: F811
    """The split had said that nothing was changed, and the page shows the old dataset alone. (The Training tab may name the
    half's folder, for that list opens no file; it shows no take.) So he means the take, not one copy of it (V4)."""
    ds, _ = split_that_died
    before, seen = _takes(ds), dict(dataset=f'{NS_NAME}/omx_f_a', meta_digest=library(hub, tmp_path)['omx_f_a']['meta_digest'])
    job = do(service, 'delete_dataset', **seen) if all_of_it else do(service, 'edit', op='delete', episodes=[2], **seen)
    service.recover_all()
    assert job['state'] == 'done', job
    assert {name: _takes(dataset(hub, name)) for name in layout(hub)} == ({} if all_of_it else {'omx_f_a': before[:2]})


def test_a_half_nobody_can_read_now_stops_the_edit_and_nothing_is_changed(service, hub, monkeypatch, split_that_died):  # noqa: F811
    ds, part = split_that_died
    before, there = _takes(ds), {p: sorted(os.listdir(p)) for p in (ds, part)}

    def unread(*_):
        raise PermissionError(13, 'another program holds it')
    with monkeypatch.context() as held:
        held.setattr(HS, 'undo_split', unread)
        with pytest.raises((E.DataEditError, PermissionError)):
            E.delete_episodes_v3(str(ds), [2])
    assert _takes(ds) == before and {p: sorted(os.listdir(p)) for p in (ds, part)} == there, 'and no build is left'


def test_a_folder_that_is_no_dataset_ends_no_start(service, hub, monkeypatch, split_that_died):  # noqa: F811
    """Somebody copied it in, and its name is too long for a dataset on Windows. The start counts what it shows and asked for
    the folder a dataset of that name would get: that error ended the whole recovery, and the dead split beside it stayed."""
    ds, part = split_that_died
    before, odd = _takes(ds), ds.with_name('omx_f_' + 'n' * 60)
    odd.mkdir()
    (odd / 'notiz.txt').write_text('x', encoding='utf-8')
    monkeypatch.setattr(PC, 'MAX_PATH_CHARS', len(os.path.join(part, 'gen-00000000', P._LONGEST_FILE)) + 20)
    with pytest.raises(P.DatasetPathError):
        P.live_dir(odd)
    service.recover_all()
    assert not P.halves_of(ds) and not part.exists() and _takes(ds) == before, 'settled all the same'
    assert (odd / 'notiz.txt').exists()


def test_a_restored_older_copy_never_takes_the_newer_episodes_off_the_hub(service, hub, tmp_path):  # noqa: F811
    """The record told of the content before it: the healthy copy was refused as damaged („Lösche ihn"), and once it was
    edited its upload, sure of being the newest, deleted the three later episodes on Hugging Face."""
    pytest.importorskip('lerobot')
    ds, repo = dataset(hub), f'{NS_NAME}/omx_f_a'
    build_real_dataset(P.generation_dir(ds, G1), sessions=((12, 13),))
    HS.point_to(ds, G1)
    shutil.copytree(ds, tmp_path / 'backup')
    newer = P.generation_dir(ds, G2)
    build_real_dataset(newer, sessions=((12, 13), (12, 12, 12)))
    HS.point_to(ds, G2)
    shutil.rmtree(ds / G1)
    head = hub.FS.put_tree(repo, newer, private=False, title='seed')
    S.write_record(ds, {'v': 1, 'repo_id': repo, 'hub_sha': head, 'files': S.files_manifest(newer), 'display_name': 'a',
                        'local_digest': S.meta_digest(newer), 'hub_trees': {'data': 'x'}, 'private': True})
    assert S.read_record(ds)['hub_sha'] == head
    shutil.copytree(tmp_path / 'backup', ds, dirs_exist_ok=True)
    assert P.live_dir(ds).name == G1
    assert S.read_record(ds) == {'v': 1, 'repo_id': repo, 'display_name': 'a', 'private': True}, 'what the student chose'
    assert _uploaded(hub, ds) == ['hub_differs newer', []], 'and not „damaged"'
    E.delete_episodes_v3(str(ds), [0])
    assert 'hub_sha' not in S.read_record(ds) and S.read_record(ds)['display_name'] == 'a'
    assert _uploaded(hub, ds) == ['hub_differs conflict', []], 'the page asks which one is to stay'
    HS.point_to(ds, G2)                                                 # and back again: the newer one is still there
    assert P.live_dir(ds).name == G2


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0, reason='root may list every folder')
@pytest.mark.parametrize('synced', [True, False])
def test_an_upload_of_a_folder_nobody_may_list_takes_nothing(service, hub, synced):  # noqa: F811
    pytest.importorskip('lerobot')
    ds, repo = _local(hub), f'{NS_NAME}/omx_f_a'
    live = P.live_dir(ds)
    build_real_dataset(live, sessions=((12, 13),))
    head = hub.FS.put_tree(repo, live, private=False, title='seed')
    S.write_record(ds, {'v': 1, 'repo_id': repo, **({'hub_sha': head, 'files': S.files_manifest(live)} if synced else {})})
    camera = next((live / 'videos').iterdir())
    with D.nobody_may_read(camera):
        with pytest.raises(PermissionError):
            os.listdir(camera)
        said, gone = _uploaded(hub, ds)
    assert (said, gone) == ('PermissionError', [])
    assert len(os.listdir(camera)) > 0


UPLOAD_WITH_A_HELD_RECORD = '''
import json, sitecustomize, sys
from huggingface_hub import HfApi
from ntfs_like import NtfsLike
from physical_ai_server.data_processing import dataset_sync as S, hub_sync as H
create = HfApi.create_commit
def commit(self, *a, **k):
    out = create(self, *a, **k)
    NtfsLike(shut=[S.record_path(sys.argv[1])]).__enter__()             # a scanner opens it right then, for good
    return out
HfApi.create_commit = commit
print(json.dumps(H.upload(sys.argv[1], sys.argv[2], private=False)["commit"]))
'''


def test_an_upload_that_landed_is_never_called_failed_for_a_held_record(service, hub):  # noqa: F811
    """The data is on Hugging Face. The record is written by the next decision, which knows the commit by its title."""
    pytest.importorskip('lerobot')
    ds = _local(hub)
    build_real_dataset(P.live_dir(ds), sessions=((12, 13),))
    S.record_path(ds).unlink()
    S.write_record(ds, {'v': 1, 'repo_id': f'{NS_NAME}/omx_f_a'})
    code = D.with_path(UPLOAD_WITH_A_HELD_RECORD, hub.env.fakehub, D.PKG_PARENT, Path(__file__).parent)
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', code, str(ds), f'{NS_NAME}/omx_f_a'],
                         env=D.child_env(hub), capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert out.returncode == 0 and len(json.loads(out.stdout.splitlines()[-1])) == 40, out.stderr[-1500:]
    assert 'hub_sha' not in S.read_record(ds)


UPLOAD = '''
import json, sitecustomize, sys
from huggingface_hub import HfApi
from physical_ai_server.data_processing import hub_sync as H
H.upload(sys.argv[1], sys.argv[2], private=False)
print(json.dumps(H.hub_view(HfApi(), sys.argv[2])['last']['meta']['title']))
'''


def test_an_upload_sends_todays_folder_under_the_datasets_own_name(service, hub):  # noqa: F811
    pytest.importorskip('lerobot')
    ds = _local(hub)
    new = P.generation_dir(ds, G2)
    build_real_dataset(new, sessions=((12, 13),))
    HS.point_to(ds, G2)
    P.mark_path(ds, G1).touch()
    S.record_path(ds).unlink()
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(UPLOAD, hub.env.fakehub, D.PKG_PARENT),
                          str(ds), f'{NS_NAME}/omx_f_a'], env=D.child_env(hub), capture_output=True, text=True,
                         encoding='utf-8', timeout=120)
    assert out.returncode == 0, out.stderr[-3000:]
    assert json.loads(out.stdout.splitlines()[-1]) == f'{S.marker(S.meta_digest(new))} EduBotics: omx_f_a'


def test_a_kill_right_after_the_pointer_keeps_the_new_dataset(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The build's folder IS the dataset by then: the supervisor's clean-up of „its tmp" must not take it."""
    head, src = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    r = download(service, hub, monkeypatch, 'at_the_pointer', 'replace', head,
                 cancel_when=lambda: P.read_layout(ds).live != G1)
    assert r == {'ok': False, 'code': 'cancelled'}
    assert S.meta_digest(P.live_dir(ds)) == S.meta_digest(src) and S.read_record(ds)['hub_sha'] == head
    assert layout(hub) == {'omx_f_a': P.live_dir(ds).name}


def test_the_page_sees_the_bytes_of_a_download_arrive(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The worker draws its folder's name, so it says where it is: measured anywhere else a large dataset stood at 0 %
    and was ended as stalled."""
    head, src = D.seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'd2_dl_wrapper')
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    done = []
    process = NS.DownloadProcess(service, D.request(hub, f'{NS_NAME}/omx_f_a', dataset(hub), 'new', head),
                                 on_progress=lambda now, total: done.append(now))
    whole = sum(p.stat().st_size for p in src.rglob('*') if p.is_file())
    D._kill_when(process, lambda: bool(done) and max(done) >= whole)
    assert max(done) >= whole > 0


def test_a_kill_in_the_middle_keeps_the_old_dataset_and_its_crash_marker(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    S.session_marker_path(ds).write_text('{}', encoding='utf-8')
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    r = download(service, hub, monkeypatch, 'no_cleaner', 'replace', head, cancel_when=lambda: building(ds))
    assert r == {'ok': False, 'code': 'cancelled'}
    assert S.read_record(ds)['hub_sha'] == 'old' and S.session_marker_path(ds).exists()
    S.session_marker_path(ds).unlink()
    assert layout(hub) == {'omx_f_a': G1}


def test_the_workers_start_in_an_isolated_interpreter(tmp_path):
    """The native app's interpreter reads no PYTHONPATH (-I): ``python -m physical_ai_server…`` found no package
    there, so no edit and no download ever started. The child runs the service's own start of the edit worker."""
    code = textwrap.dedent('''
        import json, sys
        from physical_ai_server.daten import node_service as NS
        import types
        node = types.SimpleNamespace(get_logger=lambda: types.SimpleNamespace(info=print))
        svc = NS.DatenService(node, root=sys.argv[1], ros=False, start_threads=False, secret=b"s" * 32)
        print(json.dumps(svc.run_edit_process({"mode": "nichts"})))
    ''')
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(code, D.PKG_PARENT), str(tmp_path)],
                         cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.splitlines()[-1])['message'] == NS.T.UNKNOWN_MODE_DE, out.stdout
