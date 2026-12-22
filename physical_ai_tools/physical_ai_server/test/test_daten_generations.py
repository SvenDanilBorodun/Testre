#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Daten on datasets stored in generations, as on Windows (spec C, C5-05), through the real service.

``DatenService`` runs its real edit and download workers as processes against the fake hub, the sidecar's
``Library`` reads the results: every action leaves exactly one folder per dataset, sibling files under the
dataset's own name, and what the page is told is what is on the disk. Then the Windows half of the download's
clean-up: no cleaner process, the supervisor removes what an ended worker left, and never the folder that became
the dataset.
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
pytest.importorskip('pyarrow')

from daten_timeout import per_test_time_limit  # noqa: E402,F401
import generation_mode  # noqa: E402
import test_daten_download_worker as D  # noqa: E402
from test_daten_download_worker import env, hub  # noqa: E402,F401 — fixtures
from physical_ai_server.daten import library as L  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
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


def layout(hub):  # noqa: F811
    """The namespace folder judged: ``{dataset: its one generation}``; no other file or folder than a dataset may
    have, each under the dataset's own name."""
    ns = hub.root / NS_NAME
    names = sorted(os.listdir(ns))
    out = {}
    for name in names:
        m = re.fullmatch(r'(\w+)\.gen-(\d+)', name)
        if m:
            assert m[1] not in out, f'two generations of {m[1]}: {names}'
            out[m[1]] = int(m[2])
    for name in names:
        base = re.sub(r'(\.gen-\d+|\.current|\.sync\.json|\.lock)$', '', name).lstrip('.')
        assert base in out or name.endswith('.lock'), f'{name}: {names}'
        assert not re.search(r'\.gen-\d+\.', name), name
    return out


def test_every_edit_leaves_one_generation_and_the_page_sees_it(service, hub, tmp_path):  # noqa: F811
    pytest.importorskip('lerobot')
    build_real_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), sessions=((12, 13, 12),))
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
    build_real_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), sessions=((12,),), seed=7)
    sent = []
    worker = types.SimpleNamespace(is_alive=lambda: True, is_busy=lambda: False, is_processing=False)

    def send(request):
        sent.append(dict(request, episodes=S.meta_digest(request['local_dir'])))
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
    assert [Path(r['local_dir']).name for r in sent] == ['omx_f_a.gen-2']
    assert sent[0]['episodes'] == library(hub, tmp_path)['omx_f_a']['meta_digest']


def test_an_interrupted_recording_is_judged_and_a_start_writes_the_missing_pointers(service, hub):  # noqa: F811
    pytest.importorskip('lerobot')
    root = build_real_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), sessions=((12, 13),))
    S.session_marker_path(root).write_text('{}')
    assert service.recover_all() == [(f'{NS_NAME}/omx_f_a', 'recovered'), (f'{NS_NAME}/omx_f_a', 'intact')]
    assert not S.session_marker_path(root).exists() and P.read_pointer(P.logical_path(root)) == 1


def test_a_start_clears_a_split_that_only_left_its_journal(service, hub):  # noqa: F811
    """The last step of a split is its journal's removal: both datasets stand, and nothing else tells of it."""
    root = build_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), lengths=(20,))
    HS.recover(P.logical_path(root))
    S.write_json_atomic(S.journal_path(root), {'op': 'split', 'path': str(root), 'records': {},
                                               'new': str(root.with_name('omx_f_b.gen-1'))})
    assert HS.leftover_datasets(root.parent) == set()
    service.recover_all()
    assert not S.journal_path(root).exists() and P.dataset_dir(P.logical_path(root)) == root


def test_the_recorders_lease_and_the_jobs_lease_are_one(service, hub):  # noqa: F811
    root = P.dataset_dir(hub.root / NS_NAME / 'omx_f_a')
    for recording_into in (root, P.logical_path(root)):
        service.node.on_recording = True
        service.node.data_manager = types.SimpleNamespace(_save_path=recording_into)
        assert service.busy_kind(root) == service.busy_kind(P.logical_path(root)) == 'record'
        assert service.state_payload()['busy'] == [{'id': f'{NS_NAME}/omx_f_a', 'kind': 'record'}]


def test_an_id_that_looks_like_a_generation_is_refused(service, hub):  # noqa: F811
    build_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), lengths=(20,))
    refused = service.command('delete_dataset', json.dumps({'dataset': f'{NS_NAME}/omx_f_a.gen-1',
                                                            'meta_digest': '0' * 64}))
    assert (refused['code'], refused['message']) == ('outside', P.RESERVED_NAME_DE)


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
        def stop(logical, n):
            point_to(logical, n)
            time.sleep(3600)
        H.point_to = stop
        runpy.run_module('d2_dl_wrapper', run_name='__main__')
    ''',
}


def download(service, hub, monkeypatch, wrap, mode, head, cancel_when=None):  # noqa: F811
    (hub.env.wrap / f'dl_{wrap}.py').write_text(textwrap.dedent(WRAPS[wrap]))
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', f'dl_{wrap}')
    logical = hub.root / NS_NAME / 'omx_f_a'
    digest = S.meta_digest(P.dataset_dir(logical)) if mode == 'replace' else None
    process = NS.DownloadProcess(service, D.request(hub, f'{NS_NAME}/omx_f_a', P.dataset_dir(logical), mode, head,
                                                    meta_digest=digest))
    return D._kill_when(process, cancel_when) if cancel_when else process.run(threading.Event())


def _local(hub):  # noqa: F811
    root = build_dataset(P.dataset_dir(hub.root / NS_NAME / 'omx_f_a'), lengths=(20,))
    P.pointer_path(P.logical_path(root)).write_text('1')
    S.write_record(root, {'v': 1, 'repo_id': f'{NS_NAME}/omx_f_a', 'hub_sha': 'old'})
    return root


def test_a_download_replaces_a_dataset_whose_files_another_program_holds(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """This process is the other program (``open`` shares no deletion on Windows); elsewhere the worker is refused
    what NTFS would refuse it."""
    head, src = D.seed(hub, 'omx_f_a', tmp_path)
    root = _local(hub)
    held = [str(next((root / 'data').rglob('*.parquet'))), str(next((root / 'videos').rglob('*.mp4')))]
    before = [Path(f).read_bytes() for f in held]
    monkeypatch.setenv('HELD', json.dumps(held))
    with open(held[0], 'rb') as parquet, open(held[1], 'rb') as video:
        r = download(service, hub, monkeypatch, 'held', 'replace', head)
        assert [parquet.read(), video.read()] == before
    assert r['ok'], r
    live = P.dataset_dir(P.logical_path(root))
    assert live.name == 'omx_f_a.gen-2' and S.meta_digest(live) == S.meta_digest(src)
    assert S.read_record(live)['hub_sha'] == head and all(Path(f).is_file() for f in held)
    service.recover_all()                                               # the program is gone at the next start
    assert layout(hub) == {'omx_f_a': 2}


def test_a_pointer_another_program_holds_is_said_in_german(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    root = _local(hub)
    monkeypatch.setenv('HELD', json.dumps([str(P.pointer_path(P.logical_path(root)))]))
    r = download(service, hub, monkeypatch, 'held', 'replace', head)
    assert r == {'ok': False, 'code': 'file_busy'}
    assert service._download_failure(r) == ('internal', NS.T.DATASET_FILE_BUSY_DE)
    assert S.read_record(root)['hub_sha'] == 'old' and layout(hub) == {'omx_f_a': 1}


def test_a_worker_its_own_watch_ended_leaves_nothing_without_a_cleaner(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The student signed out: the half of a private dataset goes at once, removed by the supervisor."""
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    ns = hub.root / NS_NAME
    build = P.dataset_dir(ns / 'omx_f_a')

    def sign_out():
        assert D._soon(lambda: D._holds_entries(build), D.WORKER_BOUND_S)
        assert P.mark_path(build).exists(), 'an unfinished build is marked before its folder is there'
        hub.token_file.write_text(next(token for token in D.TOKENS if token != D.LENA))
    threading.Thread(target=sign_out, daemon=True).start()
    r = download(service, hub, monkeypatch, 'no_cleaner', 'new', head)
    assert r == {'ok': False, 'code': 'token_changed'}
    assert sorted(os.listdir(ns)) == ['.omx_f_a.lock']


def _second_generation(hub):  # noqa: F811
    """The dataset after an edit whose old folder another program still holds: ``(old folder, today's)``."""
    old = _local(hub)
    new = P.generation_dir(P.logical_path(old), 2)
    build_dataset(new, lengths=(20, 21))
    HS.point_to(P.logical_path(old), 2)
    return old, new


def test_a_stage_handed_yesterdays_folder_never_acts_on_it(service, hub, tmp_path):  # noqa: F811
    """The page's action was checked against the folder an edit replaced the moment before."""
    old, new = _second_generation(hub)
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    r = D.run_worker(hub, D.request(hub, f'{NS_NAME}/omx_f_a', old, 'replace', head, meta_digest=S.meta_digest(old)))
    assert r == {'ok': False, 'code': 'stale'}
    job_id = service._new_job('delete_dataset', [f'{NS_NAME}/omx_f_a'], [])
    service._delete_job(job_id, old, S.meta_digest(old), service._key(old))
    assert next(j for j in service.state_payload()['jobs'] if j['job_id'] == job_id)['code'] == 'stale'
    assert P.dataset_dir(P.logical_path(old)) == new and len(S.local_files(new)) > 0


UPLOAD = '''
import json, sitecustomize, sys
from huggingface_hub import HfApi
from physical_ai_server.data_processing import hub_sync as H
H.upload(sys.argv[1], sys.argv[2], private=False)
print(json.dumps(H.hub_view(HfApi(), sys.argv[2])['last']['meta']['title']))
'''


def test_an_upload_sends_todays_folder_under_the_datasets_own_name(service, hub):  # noqa: F811
    pytest.importorskip('lerobot')
    old, new = _local(hub), P.generation_dir(hub.root / NS_NAME / 'omx_f_a', 2)
    build_real_dataset(new, sessions=((12, 13),))
    HS.point_to(P.logical_path(old), 2)
    S.record_path(old).unlink()
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', D.with_path(UPLOAD, hub.env.fakehub, D.PKG_PARENT),
                          str(old), f'{NS_NAME}/omx_f_a'], env=D.child_env(hub), capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr[-3000:]
    assert json.loads(out.stdout.splitlines()[-1]) == f'{S.marker(S.meta_digest(new))} EduBotics: omx_f_a'


def test_a_kill_right_after_the_pointer_keeps_the_new_dataset(service, hub, tmp_path, monkeypatch):  # noqa: F811
    """The build's folder IS the dataset by then: the supervisor's clean-up of „its tmp" must not take it."""
    head, src = D.seed(hub, 'omx_f_a', tmp_path)
    root = _local(hub)
    logical = P.logical_path(root)
    r = download(service, hub, monkeypatch, 'at_the_pointer', 'replace', head,
                 cancel_when=lambda: P.read_pointer(logical) == 2)
    assert r == {'ok': False, 'code': 'cancelled'}
    live = P.dataset_dir(logical)
    assert S.meta_digest(live) == S.meta_digest(src) and S.read_record(live)['hub_sha'] == head
    assert layout(hub) == {'omx_f_a': 2}


def test_a_kill_in_the_middle_keeps_the_old_dataset_and_its_crash_marker(service, hub, tmp_path, monkeypatch):  # noqa: F811
    head, _ = D.seed(hub, 'omx_f_a', tmp_path)
    root = _local(hub)
    S.session_marker_path(root).write_text('{}')
    monkeypatch.setenv('D2_HOLD_CHECK', '1')
    build = HS.build_dir(root, '')
    r = download(service, hub, monkeypatch, 'no_cleaner', 'replace', head,
                 cancel_when=lambda: D._holds_entries(build))
    assert r == {'ok': False, 'code': 'cancelled'}
    assert S.read_record(root)['hub_sha'] == 'old' and S.session_marker_path(root).exists()
    S.session_marker_path(root).unlink()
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
