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
from physical_ai_server.daten import library as L  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from test_v3_surgery_layout import build_dataset, build_real_dataset  # noqa: E402

TEST_TIMEOUT_S = 240.0
JOB_BOUND_S = 120.0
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


def layout(hub):  # noqa: F811
    """The namespace folder judged: ``{dataset: its one generation}``; no other file or folder than a dataset may
    have, each under the dataset's own name."""
    ns, out = hub.root / NS_NAME, {}
    for name in sorted(os.listdir(ns)):
        if (ns / name).is_dir():
            inside = sorted(os.listdir(ns / name))
            assert inside == ['current', f'gen-{P.read_layout(ns / name).live}'], f'{name}: {inside}'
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

    assert do(service, 'edit', op='delete', dataset=a, meta_digest=before['meta_digest'],
              episodes=[1])['state'] == 'done'
    now = library(hub, tmp_path)
    assert now['omx_f_a']['total_episodes'] == 2 and now['omx_f_a']['meta_digest'] != before['meta_digest']
    assert layout(hub) == {'omx_f_a': 2}

    split = do(service, 'edit', op='split', dataset=a, meta_digest=now['omx_f_a']['meta_digest'], episodes=[0],
               new_name='teil', owner_ns=NS_NAME)
    assert (split['state'], split['kept'], split['moved']) == ('done', 1, 1), split
    now = library(hub, tmp_path)
    assert {n: e['total_episodes'] for n, e in now.items()} == {'omx_f_a': 1, 'omx_f_teil': 1}
    assert now['omx_f_teil']['display_name'] == 'teil' and layout(hub) == {'omx_f_a': 3, 'omx_f_teil': 1}

    merge = do(service, 'edit', op='merge', new_name='alles', owner_ns=NS_NAME, datasets=[
        {'id': f'{NS_NAME}/{n}', 'meta_digest': now[n]['meta_digest']} for n in ('omx_f_a', 'omx_f_teil')])
    assert (merge['state'], merge['episodes']) == ('done', 2), merge
    assert layout(hub) == {'omx_f_a': 3, 'omx_f_teil': 1, 'omx_f_alles': 1}
    exists = service.command('edit', json.dumps({
        'op': 'split', 'dataset': f'{NS_NAME}/omx_f_alles', 'episodes': [0], 'new_name': 'teil', 'owner_ns': NS_NAME,
        'meta_digest': library(hub, tmp_path)['omx_f_alles']['meta_digest']}))
    assert exists['code'] == 'exists'

    gone = do(service, 'delete_dataset', dataset=f'{NS_NAME}/omx_f_teil',
              meta_digest=now['omx_f_teil']['meta_digest'])
    assert gone['state'] == 'done' and set(layout(hub)) == {'omx_f_a', 'omx_f_alles'}
    assert set(library(hub, tmp_path)) == {'omx_f_a', 'omx_f_alles'}


def test_keep_both_uploads_the_generation_it_made(service, hub, tmp_path):  # noqa: F811
    pytest.importorskip('lerobot')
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
    entry = library(hub, tmp_path)['omx_f_a']
    job = do(service, 'keep_both', dataset=f'{NS_NAME}/omx_f_a', expected_hub_sha=head,
             meta_digest=entry['meta_digest'])
    assert (job['state'], job['episodes']) == ('done', 3), job
    assert layout(hub) == {'omx_f_a': 2}
    assert [r['local_dir'] for r in sent] == [str(dataset(hub).resolve())]
    assert sent[0]['episodes'] == library(hub, tmp_path)['omx_f_a']['meta_digest']


def test_an_interrupted_recording_is_judged_and_a_start_writes_the_missing_pointers(service, hub):  # noqa: F811
    pytest.importorskip('lerobot')
    build_real_dataset(P.live_dir(dataset(hub)), sessions=((12, 13),))
    S.session_marker_path(dataset(hub)).write_text('{}', encoding='utf-8')
    assert service.recover_all() == [(f'{NS_NAME}/omx_f_a', 'recovered'), (f'{NS_NAME}/omx_f_a', 'intact')]
    assert not S.session_marker_path(dataset(hub)).exists() and layout(hub) == {'omx_f_a': 1}


def test_a_start_clears_a_split_that_only_left_its_journal(service, hub):  # noqa: F811
    """The last step of a split is its journal's removal: both datasets stand, and nothing else tells of it."""
    ds = _local(hub)
    S.write_json_atomic(S.journal_path(ds), {'op': 'split', 'path': str(ds), 'new': str(dataset(hub, 'omx_f_b')),
                                             'was': 'of the old content', 'part': 'of the new one'})
    assert HS.leftover_datasets(ds.parent) == set()
    service.recover_all()
    assert not S.journal_path(ds).exists() and layout(hub) == {'omx_f_a': 1}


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
        with pytest.raises(L.LibraryError) as overloaded:               # 503 with Retry-After: the page asks again
            sidecar.scan([NS_NAME])
        assert overloaded.value.code == 'overloaded'
    with NtfsLike(shut=[S.record_path(ds)]), pytest.raises(L.LibraryError):
        sidecar.scan([NS_NAME])
    assert [e['id'] for e in sidecar.scan([NS_NAME])] == [f'{NS_NAME}/omx_f_a']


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
    (``NtfsLike`` holds Python's own ``open``)."""
    held = []

    def refusing(real):
        def read(path, *a, **k):
            if any(os.path.samefile(path, one) for one in held):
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
        with pytest.raises(L.LibraryError) as overloaded:
            sidecar.scan([NS_NAME])
        assert overloaded.value.code == 'overloaded'
        for action, args in (('delete_dataset', {}), ('edit', {'op': 'delete', 'episodes': [0]})):
            out = service.command(action, json.dumps({'dataset': f'{NS_NAME}/omx_f_a', 'meta_digest': digest, **args}))
            assert (out['code'], out['message']) == ('internal', NS.T.DATASET_FILE_BUSY_DE), (action, out)
    hold.clear()
    assert [e['state'] for e in sidecar.scan([NS_NAME])] == ['ok']


# ── an edit worker that ends without a result ─────────────────────────────────

STANDS_STILL = '''
import json, os, sys, time
from physical_ai_server.data_processing import hub_sync as H
point_to, seen = H.point_to, []
def stop(dataset, n, replaced=()):
    if os.path.basename(str(dataset)) == os.environ['BEFORE'] and n > 1:
        print('standing', flush=True)
        time.sleep(3600)
    point_to(dataset, n, replaced)
H.point_to = stop
from physical_ai_server.data_processing import edit_worker
sys.exit(edit_worker.main())
'''


def test_a_split_whose_worker_was_killed_is_taken_back_at_once(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """It stood between the split's two swaps. The next start finished the split over 20 episodes recorded since; now
    the job itself brings both datasets in line while it still holds them."""
    pytest.importorskip('lerobot')
    build_real_dataset(P.live_dir(dataset(hub)), sessions=((12, 13, 12),))
    HS.recover(dataset(hub))
    before = library(hub, tmp_path)['omx_f_a']
    monkeypatch.setenv('BEFORE', 'omx_f_a')
    started, killed = [], []

    def popen(cmd, **k):
        argv = [sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(STANDS_STILL, D.PKG_PARENT)]
        started.append(subprocess.Popen(argv, **k))
        return started[-1]
    service._popen = popen

    def kill_when_between():
        part = dataset(hub, 'omx_f_teil')
        while not (part.is_dir() and P.read_layout(part).pointed):
            time.sleep(0.02)
        time.sleep(0.3)
        killed.append(service.busy_kind(dataset(hub)))
        service._kill(started[0])
    threading.Thread(target=kill_when_between, daemon=True).start()
    job = do(service, 'edit', op='split', dataset=f'{NS_NAME}/omx_f_a', meta_digest=before['meta_digest'], episodes=[0],
             new_name='teil', owner_ns=NS_NAME)
    assert job['state'] == 'failed' and killed == ['edit'], job
    assert layout(hub) == {'omx_f_a': 1}, 'before the lease went: nothing is left for the next start'
    assert library(hub, tmp_path)['omx_f_a']['meta_digest'] == before['meta_digest']


def test_a_recovery_that_cannot_read_the_journal_touches_neither_dataset(service, hub, monkeypatch):  # noqa: F811
    """It names the split's new dataset. Unread, nobody holds that one's lease: a recording into it was running when
    the journal could be read again, and the recovery removed the folder below it."""
    ds, part = _local(hub), dataset(hub, 'omx_f_teil')
    build_dataset(P.live_dir(part), lengths=(20,))
    journal = S.journal_path(ds)
    S.write_json_atomic(journal, {'op': 'split', 'path': str(ds), 'new': str(part),
                                  'was': S.meta_digest(P.live_dir(ds)), 'part': S.meta_digest(P.live_dir(part))})
    read, refusals = S.read_json, [PermissionError(13, 'Permission denied', str(journal))]

    def held_at_first(path):
        if Path(path) == journal and refusals:
            raise refusals.pop()
        return read(path)
    monkeypatch.setattr(S, 'read_json', held_at_first)
    service.node.on_recording, service.node.data_manager = True, types.SimpleNamespace(_save_path=part)
    service.recover_all()
    assert not refusals and P.live_dir(part).is_dir() and journal.exists()
    service.node.on_recording = False
    service.recover_all()
    assert not part.exists() and P.live_dir(ds).is_dir(), 'taken back once both are held'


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
        point_to = H.point_to
        def stop(dataset, n, replaced=()):
            point_to(dataset, n, replaced)
            if n > 1:
                time.sleep(3600)
        H.point_to = stop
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
    build_dataset(P.live_dir(ds), lengths=(20,))
    HS.point_to(ds, 1)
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
    assert live.name == 'gen-2' and S.meta_digest(live) == S.meta_digest(src)
    assert S.read_record(ds)['hub_sha'] == head and all(Path(f).is_file() for f in held)
    service.recover_all()                                               # the program is gone at the next start
    assert layout(hub) == {'omx_f_a': 2}


def test_a_pointer_another_program_holds_is_said_in_german(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    monkeypatch.setenv('HELD', json.dumps([str(P.pointer_path(ds))]))
    r = download(service, hub, monkeypatch, 'held', 'replace', head)
    assert r == {'ok': False, 'code': 'file_busy'}
    assert service._download_failure(r) == ('internal', NS.T.DATASET_FILE_BUSY_DE)
    assert S.read_record(ds)['hub_sha'] == 'old' and layout(hub) == {'omx_f_a': 1}


def test_a_worker_its_own_watch_ended_leaves_nothing_without_a_cleaner(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The student signed out: the half of a private dataset goes at once, removed by the supervisor."""
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    ns = hub.root / NS_NAME
    build = P.live_dir(dataset(hub))

    def sign_out():
        assert D._soon(lambda: D._holds_entries(build), D.WORKER_BOUND_S)
        assert P.mark_path(dataset(hub), 1).exists(), 'an unfinished build is marked before its folder is there'
        hub.token_file.write_text(next(token for token in D.TOKENS if token != D.LENA), encoding='utf-8')
    threading.Thread(target=sign_out, daemon=True).start()
    r = download(service, hub, monkeypatch, 'no_cleaner', 'new', head)
    assert r == {'ok': False, 'code': 'token_changed'}
    assert sorted(os.listdir(ns)) == ['.omx_f_a.lock']


def _second_generation(hub):  # noqa: F811
    """The dataset after an edit whose old folder another program still holds: ``(dataset, the old digest)``."""
    ds = _local(hub)
    digest = S.meta_digest(P.live_dir(ds))
    build_dataset(P.generation_dir(ds, 2), lengths=(20, 21))
    HS.point_to(ds, 2, [1])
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
    assert P.read_layout(ds).live == 2 and len(S.local_files(P.live_dir(ds))) > 0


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
    new = P.generation_dir(ds, 2)
    build_real_dataset(new, sessions=((12, 13),))
    HS.point_to(ds, 2, [1])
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
                 cancel_when=lambda: P.read_layout(ds).live == 2)
    assert r == {'ok': False, 'code': 'cancelled'}
    assert S.meta_digest(P.live_dir(ds)) == S.meta_digest(src) and S.read_record(ds)['hub_sha'] == head
    assert layout(hub) == {'omx_f_a': 2}


def test_a_kill_in_the_middle_keeps_the_old_dataset_and_its_crash_marker(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    ds = _local(hub)
    S.session_marker_path(ds).write_text('{}', encoding='utf-8')
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    build = HS.build_dir(ds, '')
    r = download(service, hub, monkeypatch, 'no_cleaner', 'replace', head,
                 cancel_when=lambda: D._holds_entries(build))
    assert r == {'ok': False, 'code': 'cancelled'}
    assert S.read_record(ds)['hub_sha'] == 'old' and S.session_marker_path(ds).exists()
    S.session_marker_path(ds).unlink()
    assert layout(hub) == {'omx_f_a': 1}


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
