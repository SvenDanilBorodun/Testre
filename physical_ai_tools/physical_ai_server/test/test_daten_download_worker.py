"""Daten 2.0 — the ONE download process, ``daten/download_worker.py`` (spec §E3,
S-2), against the Appendix K fake hub, each run a real subprocess.

The fake hub is the harness's (``robotis_ai_setup/tests/test_hub_sync_upload.py``
holds its two source files verbatim, spec Appendix K): huggingface_hub's own
client on a patched transport whose server rules are the real hub's. The
datasets are real v3.0 trees (``test_v3_surgery_layout.build_dataset``).
LeRobot exists only in the image, so a small wrapper stands in for its final
load check (a ``meta/NOLOAD`` file makes it fail) and, for two cases, narrows
the free disk or flips one transferred byte; the worker's code is unchanged.

Proven: a token fingerprint mismatch → ``token_changed`` before any request; the
worker's own watch — the slot changed with nobody polling, its parent killed —
ends it with the tmp removed (G-14, P29); ``replace`` without a digest →
``invalid``, with another digest → ``stale``, before any request (T-1 c);
``new``/``replace``/``sync``/``copy`` with their records (``hub_sha``,
``hub_trees``, ``files``; a copy's ``source`` and the source's visibility);
``replace`` over a crashed dataset removes its marker (H-1); old format / other
robot / unsupported / broken refused with the tmp removed and the target
untouched (one wrong byte → ``broken``, P28); the disk refusal carries
``free``/``need``; ``keep`` (the local gate first, no swap, no record) and
``base`` (data/+meta/, videos linked when the hashes match, fetched otherwise);
``HF_HUB_DISABLE_XET`` set by the supervisor. And the supervisor: a check slower
than the stall time survives on its heartbeats (H-10); a kill between the
swap's renames is recovered at once (H-9); a kill after the next record and
before the first rename keeps the old content, record and marker, with no
leftover (U-1, P35).
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types

import pytest

pytest.importorskip('huggingface_hub')
pytest.importorskip('httpx')
pytest.importorskip('av')
pytest.importorskip('pyarrow')

from child_path import with_path  # noqa: E402
from daten_timeout import per_test_time_limit  # noqa: E402,F401 — V1-3: a hang fails within the limit

# The slowest test here took 90.6 s at worst, in a --cpus=1 container beside 48 CPU
# burners (2026-12-14); the default 120 s is not 2x that.
TEST_TIMEOUT_S = 240.0

from physical_ai_server.daten import contract as C  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.daten import download_worker as W  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import hf_token_store  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from test_v3_surgery_layout import build_dataset  # noqa: E402

PKG_PARENT = Path(__file__).resolve().parents[1]
HUB_TESTS = PKG_PARENT.parents[1] / 'robotis_ai_setup' / 'tests' / 'test_hub_sync_upload.py'
# C5-05: today's swap, its fixed tmp names, and the cleaner process with the POSIX signals its tests use. With
# generations (Windows; a run with ``-p generation_mode``) nothing is renamed and the supervisor removes what a
# worker leaves: ``test_daten_generations.py`` and ``test_dataset_generations.py`` hold the same rules there.
renames_only = pytest.mark.skipif(P.generations_on(), reason='the swap by two renames and its cleaner')
LENA = 'hf_harnesslenaAAAAAAAAAAAAAAAAAA'
TOKENS = {LENA: {'name': 'lena-schmidt', 'orgs': []},
          'hf_harnessotherAAAAAAAAAAAAAAAAA': {'name': 'someone-else', 'orgs': []}}

WRAPPER = textwrap.dedent('''
    """TEST-ONLY: the download worker with LeRobot's final load check stubbed
    (LeRobot is image-only), two optional narrowings and, for the cleaner's tests, a
    stage held before its check, an old tmp its cleanup cannot remove and the processes
    it starts started stopped; the worker is unchanged."""
    import os, pathlib, sys, types
    def _load(repo_id, root=None, **kw):
        if (pathlib.Path(root) / 'meta' / 'NOLOAD').exists():
            raise RuntimeError('does not load')
    local = types.ModuleType('physical_ai_server.data_processing.lerobot_local')
    local.LeRobotDataset = _load
    sys.modules[local.__name__] = local
    from physical_ai_server.daten import download_worker as W
    from physical_ai_server.data_processing import hub_sync as H
    if os.environ.get('D2_FREE_BYTES'):
        H._disk_free = lambda p: int(os.environ['D2_FREE_BYTES'])
    if os.environ.get('D2_FLIP'):
        _real = H._verify_against_listing
        def _flip(tmp, listing, progress=None):
            f = pathlib.Path(tmp) / os.environ['D2_FLIP']
            b = bytearray(f.read_bytes()); b[len(b) // 2] ^= 0xFF; f.write_bytes(bytes(b))
            return _real(tmp, listing, progress)
        H._verify_against_listing = _flip
    if os.environ.get('D2_SAY_FLUSHED'):
        _fsync = H.PC.fsync_file
        def _flushed(path):
            _fsync(path)
            print('FLUSHED::' + pathlib.Path(path).name, flush=True)
        H.PC.fsync_file = _flushed
    if os.environ.get('D2_HOLD_CHECK'):              # held with its tmp written, until its watch ends it
        import time
        H._verify_against_listing = lambda *a, **k: time.sleep(3600)
    if os.environ.get('D2_TMP_STAYS'):               # the cleanup cannot remove an old tmp (EACCES, a held handle)
        import shutil
        _stays = types.ModuleType('shutil')
        _stays.__dict__.update(vars(shutil))
        def _rmtree(path, *a, **k):
            if not str(path).endswith(H.TMP_SUFFIXES):
                shutil.rmtree(path, *a, **k)
        _stays.rmtree = _rmtree
        H.shutil = _stays
    if os.environ.get('D2_STOP_CLEANER'):
        import json, signal, subprocess
        class _Stopped(subprocess.Popen):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                os.kill(self.pid, signal.SIGSTOP)
                print('SPAWNED::' + json.dumps([self.pid, list(self.args)]), flush=True)
        subprocess.Popen = _Stopped
    sys.exit(W.main())
''')


def _load_harness():
    spec = importlib.util.spec_from_file_location('_d2_hub_harness', str(HUB_TESTS))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def env(tmp_path_factory):
    base = tmp_path_factory.mktemp('d2_dl')
    harness = _load_harness()
    fakehub = harness.write_fakehub(base / 'fakehub')
    hub_root = base / 'hub'
    hub_root.mkdir()
    (base / 'wrap').mkdir()
    (base / 'wrap' / 'd2_dl_wrapper.py').write_text(WRAPPER, encoding='utf-8')
    saved = os.environ.get('FAKEHUB_ROOT')
    os.environ['FAKEHUB_ROOT'] = str(hub_root)
    sys.path.insert(0, str(fakehub))
    try:
        sys.modules.pop('fakehub_store', None)
        import fakehub_store as FS
    finally:
        sys.path.remove(str(fakehub))
    # Where LeRobot reads a dataset through: a short folder, as the native app has one (robot_env.READ_CACHE). Its whole path
    # comes a second time in a name inside it, and Windows opens none of 260 characters.
    cache = tempfile.mkdtemp()
    yield types.SimpleNamespace(base=base, fakehub=fakehub, hub_root=hub_root, wrap=base / 'wrap', FS=FS, cache=cache)
    shutil.rmtree(cache, ignore_errors=True)
    if saved is None:
        os.environ.pop('FAKEHUB_ROOT', None)
    else:
        os.environ['FAKEHUB_ROOT'] = saved


@pytest.fixture()
def hub(env, tmp_path):
    for d in ('repos', 'blobs', 'cache'):
        shutil.rmtree(env.hub_root / d, ignore_errors=True)
    for f in ('audit.log', 'faults.json'):
        (env.hub_root / f).unlink(missing_ok=True)
    (env.hub_root / 'tokens.json').write_text(json.dumps(TOKENS), encoding='utf-8')
    token_file = tmp_path / 'token'
    token_file.write_text(LENA, encoding='utf-8')
    root = tmp_path / 'datasets'
    (root / 'lena-schmidt').mkdir(parents=True)
    return types.SimpleNamespace(env=env, FS=env.FS, token_file=token_file, root=root, tmp=tmp_path,
                                 audit=lambda: [json.loads(x) for x in (env.hub_root / 'audit.log').read_text(encoding='utf-8')
                                                .splitlines()] if (env.hub_root / 'audit.log').exists() else [])


def child_env(hub, **extra):
    e = dict(os.environ)
    for k in ('HF_TOKEN', 'HF_HUB_OFFLINE', 'HF_ENDPOINT'):
        e.pop(k, None)
    e.update({'FAKEHUB_ROOT': str(hub.env.hub_root), 'HF_TOKEN_PATH': str(hub.token_file),
              'HF_HUB_DISABLE_TELEMETRY': '1', 'HF_HOME': str(hub.tmp / 'hf_home'), 'HF_DATASETS_CACHE': hub.env.cache,
              'HF_HUB_DISABLE_XET': '1'})
    e.update({k: str(v) for k, v in extra.items()})
    return e


def child(hub, module='d2_dl_wrapper'):
    """``python -m <module>`` with the fake hub (its ``sitecustomize`` patches the client), the package and the
    test's own modules on the path in the child's own code: the native interpreter ignores PYTHONPATH."""
    return [sys.executable, '-X', 'utf8', '-I', '-c', with_path(
        f"import sitecustomize, runpy\nrunpy.run_module({module!r}, run_name='__main__')", hub.env.fakehub,
        PKG_PARENT, hub.env.wrap)]


def request(hub, repo, target, mode, revision=None, **kw):
    req = {'repo_id': repo, 'revision': revision, 'target_dir': str(target), 'mode': mode,
           'display_name': kw.pop('display_name', None), 'robot_type': kw.pop('robot_type', 'omx_f'),
           'token_fp': kw.pop('token_fp', hf_token_store.fingerprint(LENA)), 'private': None,
           'meta_digest': kw.pop('meta_digest', None)}
    assert not kw
    return req


def run_worker(hub, req, timeout=120, **extra):
    r = subprocess.run(child(hub), input=json.dumps(req) + '\n', text=True, capture_output=True,
                       env=child_env(hub, **extra), timeout=timeout)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith('DL_RESULT::')]
    assert len(lines) == 1, (r.stdout[-2000:], r.stderr[-3000:])
    return json.loads(lines[0][len('DL_RESULT::'):])


def seed(hub, name, tmp_dir, lengths=(20, 21), repo=None, private=False, **build):
    src = build_dataset(Path(tmp_dir) / 'src' / name, lengths=lengths, **build)
    return hub.FS.put_tree(repo or f'lena-schmidt/{name}', src, private=private, title='seed'), src


def no_request_answers(hub):
    """Every hub call from now on fails with a 500: a refusal whose code is not
    a network class was decided before any request."""
    (hub.env.hub_root / 'faults.json').write_text(json.dumps([{'op': '*', 'kind': '500', 'times': None}]),
                                                  encoding='utf-8')


def tree_digest(path):
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(Path(path).rglob('*')) if p.is_file()}


# ── the token and the request ────────────────────────────────────────────────

def test_a_foreign_token_fingerprint_is_refused_before_any_request(hub, tmp_path):
    seed(hub, 'omx_f_a', tmp_path)
    no_request_answers(hub)
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', hub.root / 'lena-schmidt/omx_f_a', 'new',
                                token_fp='0' * 16))
    assert r == {'ok': False, 'code': 'token_changed'}
    assert not (hub.root / 'lena-schmidt/omx_f_a').exists()


def test_replace_needs_the_digest_and_refuses_a_stale_one_before_any_request(hub, tmp_path):
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    before = tree_digest(target)
    no_request_answers(hub)
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'replace', head))
    assert r['code'] == 'invalid'
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'replace', head, meta_digest='0' * 64))
    assert r['code'] == 'stale'
    assert tree_digest(target) == before
    assert not HS.tmp_path_of(target, 'replace').exists()


@contextlib.contextmanager
def nobody_may_read(path):
    """A file whose bytes, or a folder whose names, stay unknown while the path itself still works: Windows' own right to
    read it, denied to everyone (the SID, whatever the language), and what POSIX has for it, which root does not ask."""
    if os.name != 'nt':
        mode = path.stat().st_mode
        path.chmod(0o100 if path.is_dir() else 0)
        try:
            yield
        finally:
            if path.exists():
                path.chmod(mode)
        return
    everyone = '*S-1-1-0'
    subprocess.run(['icacls', str(path), '/deny', f'{everyone}:(RD)', '/Q'], check=True, capture_output=True, timeout=60)
    try:
        yield
    finally:
        if path.exists():
            subprocess.run(['icacls', str(path), '/remove:d', everyone, '/Q'], check=True, capture_output=True, timeout=60)


def _the_online_version_over_a_copy_nobody_could_read(hub, tmp_path):
    """The local copy, and the download the page asks for once it was unreadable for minutes."""
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    return target, request(hub, 'lena-schmidt/omx_f_a', target, 'replace', head, meta_digest=C.UNREADABLE_DIGEST)


def test_the_online_version_never_replaces_a_copy_that_answers_again(hub, tmp_path):
    target, asked = _the_online_version_over_a_copy_nobody_could_read(hub, tmp_path)
    before = tree_digest(target)
    assert run_worker(hub, asked)['code'] == 'stale' and tree_digest(target) == before


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0, reason='root may read every file')
def test_the_online_version_replaces_a_copy_that_never_answers(hub, tmp_path):
    target, asked = _the_online_version_over_a_copy_nobody_could_read(hub, tmp_path)
    stats = P.live_dir(target) / 'meta/stats.json'
    with nobody_may_read(stats):
        with pytest.raises(PermissionError):
            stats.read_bytes()
        assert run_worker(hub, asked)['ok']
    assert S.read_record(target)['hub_sha'] == asked['revision'] and (P.live_dir(target) / 'meta/stats.json').read_bytes()


# ── the modes ────────────────────────────────────────────────────────────────

def test_new_writes_the_record_with_head_trees_and_files(hub, tmp_path):
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'new', head, display_name='Würfel'))
    assert r['ok'] and r['revision'] == head and r['xet_disabled'] is True
    rec = S.read_record(target)
    assert rec['hub_sha'] == head and rec['display_name'] == 'Würfel'
    assert rec['hub_trees'] == r['trees'] and all(rec['hub_trees'][d] for d in S.SYNC_DIRS)
    assert set(rec['files']) == {p for p in tree_digest(P.live_dir(target)) if p.startswith(S.EPISODE_TOP)}
    assert rec['local_digest'] == S.meta_digest(P.live_dir(target))
    assert not HS.tmp_path_of(target, 'new').exists()
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'new', head))
    assert r['code'] == 'exists'


def test_sync_resolves_mains_head_and_replace_over_a_crash_removes_the_marker(hub, tmp_path):
    head1, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    S.write_record(target, {'v': 1, 'repo_id': 'lena-schmidt/omx_f_a', 'display_name': 'Mein Name', 'private': True})
    head2, _ = seed(hub, 'omx_f_a', tmp_path / 'v2', lengths=(20, 21, 22))
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'sync', None))
    assert r['ok'] and r['revision'] == head2
    rec = S.read_record(target)
    assert (rec['hub_sha'], rec['display_name'], rec['private']) == (head2, 'Mein Name', True)
    S.session_marker_path(target).write_text('{}', encoding='utf-8')                  # a stop/crash left it behind
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'replace', head1,
                                meta_digest=S.meta_digest(P.live_dir(target))))
    assert r['ok']
    assert not S.session_marker_path(target).exists()
    assert json.loads((P.live_dir(target) / 'meta/info.json').read_text(encoding='utf-8'))['total_episodes'] == 2


def test_a_copy_remembers_its_source_and_its_visibility(hub, tmp_path):
    head, _ = seed(hub, 'omx_f_demo', tmp_path, repo='lena-schmidt/omx_f_demo', private=True)
    target = hub.root / 'lena-schmidt/omx_f_kopie'
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_demo', target, 'copy', head, display_name='Kopie'))
    assert r['ok']
    rec = S.read_record(target)
    assert rec['source'] == {'repo_id': 'lena-schmidt/omx_f_demo', 'sha': head}
    assert (rec['repo_id'], rec['private'], rec['display_name']) == ('lena-schmidt/omx_f_kopie', True, 'Kopie')
    assert 'hub_sha' not in rec


@pytest.mark.parametrize('case', ['old_format', 'other_robot', 'unsupported', 'noload', 'flip'])
def test_each_refusal_removes_the_tmp_and_leaves_the_target(hub, tmp_path, case):
    build = {'old_format': {'codebase_version': 'v2.1'}, 'other_robot': {'robot_type': 'koch'}}.get(case, {})
    head, src = seed(hub, 'omx_f_a', tmp_path, **build)
    if case in ('unsupported', 'noload'):
        info = json.loads((src / 'meta/info.json').read_text(encoding='utf-8'))
        if case == 'unsupported':
            info['video_path'] = 'videos/{video_key}/{episode_index}.mp4'
        (src / 'meta/info.json').write_text(json.dumps(info), encoding='utf-8')
        if case == 'noload':
            (src / 'meta/NOLOAD').write_text('x', encoding='utf-8')
        head = hub.FS.put_tree('lena-schmidt/omx_f_a', src, private=False, title='odd')
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    (target / 'meta/NOLOAD').unlink(missing_ok=True)
    before = tree_digest(target)
    extra = {'D2_FLIP': 'data/chunk-000/file-000.parquet'} if case == 'flip' else {}
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'replace', head,
                                meta_digest=S.meta_digest(target)), **extra)
    assert r['code'] == {'old_format': 'old_format', 'other_robot': 'other_robot', 'unsupported': 'unsupported',
                         'noload': 'broken', 'flip': 'broken'}[case]
    P.pointer_path(target).unlink(missing_ok=True)                      # with generations a dataset without one gets it
    assert tree_digest(target) == before
    assert not HS.tmp_path_of(target, 'replace').exists()
    assert not Path(f'{target}.bak_sync').exists()


def test_the_disk_refusal_carries_free_and_need(hub, tmp_path):
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', hub.root / 'lena-schmidt/omx_f_a', 'new', head),
                   D2_FREE_BYTES=3_000_000_100)
    assert r['code'] == 'disk' and r['free'] == 3_000_000_100 and r['need'] > 100


def test_keep_runs_the_local_gate_first_and_swaps_nothing(hub, tmp_path):
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    S.session_marker_path(target).write_text('{}', encoding='utf-8')
    no_request_answers(hub)
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'keep', head))
    assert r['code'] == 'in_session'
    (hub.env.hub_root / 'faults.json').unlink()
    S.session_marker_path(target).unlink()
    S.write_record(target, {'v': 1, 'repo_id': 'lena-schmidt/omx_f_a', 'display_name': 'X'})
    before = tree_digest(target)
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'keep', head))
    assert r['ok'] and r['trees']
    assert tree_digest(target) == before
    assert S.read_record(target) == {'v': 1, 'repo_id': 'lena-schmidt/omx_f_a', 'display_name': 'X'}
    assert (HS.tmp_path_of(target, 'keep') / 'meta/info.json').is_file()


def test_base_links_the_videos_it_already_has_and_fetches_the_rest(hub, tmp_path):
    base, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    head, _ = seed(hub, 'omx_f_a', tmp_path / 'v2', lengths=(20, 21, 22), seed=5)
    assert run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'keep', head))['ok']
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'base', base))
    assert r['ok'] and r['fetched'] == 0
    bdir = HS.tmp_path_of(target, 'base')
    vids = sorted(p.relative_to(bdir).as_posix() for p in bdir.rglob('*.mp4'))
    assert vids and all((bdir / v).read_bytes() == (target / v).read_bytes() for v in vids)
    assert any(p.name == 'info.json' for p in bdir.rglob('*'))
    shutil.rmtree(bdir)
    victim = target / vids[0]
    victim.write_bytes(victim.read_bytes()[:-1] + b'\x00')                    # this copy's video differs now
    shutil.rmtree(HS.tmp_path_of(target, 'keep'))
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'base', base))
    assert r['ok'] and r['fetched'] == 1


# ── the worker's own watch (G-14, P29) ───────────────────────────────────────

SLOW = {'FAKEHUB_DELAY_S': 3}          # dataset_info 3 s, then 0.3 s per file: the tmp exists mid-download


@renames_only
def test_a_changed_slot_ends_the_worker_with_nobody_polling(hub, tmp_path):
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    p = subprocess.Popen(child(hub), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, env=child_env(hub, **SLOW), start_new_session=True)
    p.stdin.write(json.dumps(request(hub, 'lena-schmidt/omx_f_a', target, 'new', head)) + '\n')
    p.stdin.close()
    tmp = HS.tmp_path_of(target, 'new')
    deadline = time.monotonic() + 30
    while not tmp.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert tmp.exists()
    hub.token_file.write_text('hf_harnessotherAAAAAAAAAAAAAAAAA', encoding='utf-8')
    t0 = time.monotonic()
    p.wait(timeout=10)
    # The worker ended, and its cleaner removes the tmp right after (_remove_after_exit).
    while tmp.exists() and time.monotonic() - t0 < 5:
        time.sleep(0.02)
    assert time.monotonic() - t0 < 2.0
    out = p.stdout.read()
    assert 'DL_RESULT::{"ok": false, "code": "token_changed"}' in out
    assert not tmp.exists() and not target.exists()


def _running(pid):
    """True while ``pid`` still runs. ``os.kill(pid, 0)`` alone also answers for a
    process that has EXITED and is waiting to be reaped (a zombie): the orphaned
    worker's new parent is PID 1 or a subreaper, and when that one reaps is not
    the worker's doing (a sandbox init was measured reaping an exited orphan
    1.43-1.49 s after it exited, so the old probe read "still running" past the
    test's bound while the worker had ended in time). /proc says Z (zombie) or X
    (dead) for such a process; without /proc (macOS) only the signal probe is
    left, and launchd reaps at once."""
    if sys.platform == 'win32':                          # os.kill(pid, 0) would SEND it a Ctrl+C
        import ctypes
        kernel32 = ctypes.WinDLL('kernel32')
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel32.OpenProcess(0x00100000, 0, pid))            # SYNCHRONIZE
        try:
            return bool(handle) and kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        stat = Path(f'/proc/{pid}/stat').read_text(encoding='utf-8')
    except FileNotFoundError:
        if Path('/proc/self/stat').exists():
            return False                   # Linux: gone, reaped
    except OSError:
        pass
    else:
        return stat.rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _left_of(target):
    """What a worker that ended left of its download, beside the lock's file, which stays."""
    left = [p for p in target.parent.rglob('*') if p.name != S.lock_path(target).name]
    return sorted(p.relative_to(target.parent).as_posix() for p in left)


def test_a_dead_parent_ends_the_worker(hub, tmp_path):
    """On Windows by the Job Object it was started in (C5-08), elsewhere by its own watch."""
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    parent = with_path(textwrap.dedent(f'''
        import subprocess, sys, time
        from physical_ai_server.utils import platform_compat as PC
        p = PC.start_worker(subprocess.Popen, {child(hub)!r}, 10, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        p.stdin.write({json.dumps(json.dumps(request(hub, 'lena-schmidt/omx_f_a', target, 'new', head)))} + '\\n')
        p.stdin.close()
        print(p.pid, flush=True)
        time.sleep(120)
    '''), PKG_PARENT)
    sup = subprocess.Popen([sys.executable, '-c', parent], stdout=subprocess.PIPE, text=True,
                           env=child_env(hub, **SLOW))
    pid = int(sup.stdout.readline())
    try:
        assert _soon(lambda: _left_of(target), 30)                  # its build is there, mid-download
    finally:
        sup.kill()
        sup.wait()
    if not _soon(lambda: not _running(pid), 5):
        os.kill(pid, 9)
        pytest.fail('the orphaned worker kept running')
    if P.generations_on():                                          # no cleaner: the next start removes it
        _service(hub).recover_all()
    # One that nobody ended would come to its end: the dataset would be there.
    assert _soon(lambda: _left_of(target) == [], 5), 'the orphaned worker left its tmp behind, or finished'


RACE = textwrap.dedent('''
    """TEST-ONLY: eight threads keep writing into the tmp the stage made and the
    worker claimed (what snapshot_download's pool does) while the watch's exit path
    runs, exactly as the watch calls it."""
    import os, sys, threading, time
    from pathlib import Path
    from physical_ai_server.daten import download_worker as W
    tmp = Path(sys.argv[1])
    tmp.mkdir()
    W._claim_tmp(tmp)                               # as hub_sync.download's on_tmp

    def write(k):
        i = 0
        while True:
            d = tmp / 'data' / f'chunk-{k:03d}'
            try:
                d.mkdir(parents=True, exist_ok=True)
                (d / f'file-{i:05d}.parquet').write_bytes(b'x' * 4096)
            except OSError:
                pass
            i += 1
            time.sleep(0.001)

    for k in range(8):
        threading.Thread(target=write, args=(k,), daemon=True).start()
    time.sleep(0.05)
    W._remove_after_exit(tmp)
    os._exit(3)
''')


@renames_only
def test_the_tmp_goes_although_the_writers_run_until_the_exit(tmp_path):
    """The watch's exit path against writers that never stop: the tmp must be gone
    soon after the process ended. An rmtree from inside the process lost this race
    every time (8 writers: 200 of 200 trials left the tmp), which is what the
    dead-parent test caught 1 in 30 runs under load."""
    for n in range(5):
        tmp = tmp_path / f'ds{n}.tmp_sync'
        r = subprocess.run([sys.executable, '-c', with_path(RACE, PKG_PARENT), str(tmp)], capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 3, r.stderr[-2000:]
        t0 = time.monotonic()
        while tmp.exists() and time.monotonic() - t0 < 5:
            time.sleep(0.02)
        # The cleaner creates the stage lock's file only once it judged the process ended.
        lock = W._lock_path_of_tmp(tmp)
        assert not tmp.exists(), (f'trial {n}: the tmp survived the writers with '
                                  f'{sum(len(f) for _d, _s, f in os.walk(tmp))} files; the cleaner '
                                  f'{"took" if lock.exists() else "never reached"} the stage lock')



# ── VA-06: the cleaner never removes the NEXT download's tmp ─────────────────
# 2026-11-12: the cleaner takes the dataset's stage lock. 2026-12-14: it removes only
# the directory the worker's stage made, through a handle the worker took under its
# lock and handed on; before, it noted which directory the tmp was only once it ran.

def _dead_pid():
    """The pid of a process that has ended and been reaped."""
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    return p.pid


def _fill(tmp, marker):
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / 'data').mkdir(parents=True)
    (tmp / 'data' / marker).write_bytes(b'x' * 1024)


# How long a test waits for a cleaner to look at the tmp or to end (its start, then its
# 1 s lock wait): >= 2x the worst measured, 23.4 s, in a --cpus=1 container beside 48
# CPU burners (80 cleaners, 2026-12-14).
CLEANER_BOUND_S = 60.0


def _claim(tmp):
    """A handle on the directory now at ``tmp``, as the worker keeps one (``_claim_tmp``)."""
    return os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)


def _told_when_looked(flag):
    """Code put before the cleaner's: an audit hook that creates ``flag`` at the
    cleaner's first ``os.open`` of the lock (argv[4]). The cleaner opens the lock
    only after it has seen its directory still at the tmp's path, so the flag says
    the cleaner has looked — no sleep has to guess when."""
    return ('import sys\n'
            f'def _looked(event, args, lock=sys.argv[4], flag={str(flag)!r}, told=[]):\n'
            '    if event == "open" and args[0] == lock and not told:\n'
            '        told.append(True)\n'
            '        open(flag, "w").close()\n'
            'sys.addaudithook(_looked)\n')


def _moved_aside_at_the_first_removal():
    """Code put before the cleaner's: at its first removal step the directory at the
    tmp's path is moved aside and a new one, holding a file, is made at the path."""
    return ('import os, sys\n'
            'def _swap(event, args, tmp=sys.argv[2], done=[]):\n'
            '    if event in ("os.scandir", "os.remove", "os.rmdir", "shutil.rmtree") and not done:\n'
            '        done.append(True)\n'
            '        os.rename(tmp, tmp + ".moved")\n'
            '        os.mkdir(tmp)\n'
            '        open(os.path.join(tmp, "made-at-that-moment"), "w").close()\n'
            'sys.addaudithook(_swap)\n')


def _counted_lock_opens(count):
    """Code put before the cleaner's: one character into ``count`` per attempt on the
    lock (each attempt opens the lock file anew)."""
    return ('import sys\n'
            f'def _count(event, args, lock=sys.argv[4], count={str(count)!r}):\n'
            '    if event == "open" and args[0] == lock:\n'
            '        with open(count, "a") as f:\n'
            '            f.write("x")\n'
            'sys.addaudithook(_count)\n')


def _cleaner(pid, tmp, own, lock_wait_s=W.CLEANUP_LOCK_WAIT_S, before=''):
    """The cleaner as ``_remove_after_exit`` starts it, handed ``own`` (``_claim``); the
    test's copy of the handle is closed once it runs, as the worker's goes with its exit."""
    lock = W._lock_path_of_tmp(tmp)
    try:
        return subprocess.Popen([sys.executable, '-I', '-S', '-c', before + W._CLEANER, str(pid), str(tmp), '30',
                                 str(lock), str(lock_wait_s), str(own)], pass_fds=(own,))
    finally:
        os.close(own)


def _soon(done, bound=CLEANER_BOUND_S):
    """True once ``done()`` is, within ``bound`` seconds."""
    deadline = time.monotonic() + bound
    while not done():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


@renames_only
def test_the_cleaner_waits_for_the_stage_lock_and_leaves_a_download_that_holds_it(tmp_path):
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'a-left-this')
    own = _claim(tmp)
    fd = HS.stage_lock(target, wait_s=0)                    # download B started right after A ended
    try:
        t0 = time.monotonic()
        assert _cleaner(_dead_pid(), tmp, own).wait(timeout=CLEANER_BOUND_S) == 0
        assert time.monotonic() - t0 >= W.CLEANUP_LOCK_WAIT_S * 0.9   # it waited, then left
    finally:
        HS.release_lock(fd)
    assert (tmp / 'data' / 'a-left-this').exists()          # B's stage removes it itself


@renames_only
def test_the_cleaner_leaves_a_tmp_that_was_made_anew_while_it_waited(tmp_path):
    """A „Beide behalten" copy outlives its download stage WITHOUT the lock: a B
    that re-created the tmp and released the lock inside the cleaner's wait must
    not lose it."""
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'a-left-this')
    looked = tmp_path / 'cleaner-looked'
    own = _claim(tmp)
    fd = HS.stage_lock(target, wait_s=0)
    try:
        proc = _cleaner(_dead_pid(), tmp, own, lock_wait_s=10, before=_told_when_looked(looked))
        assert _soon(looked.exists), 'the cleaner never reached the stage lock'   # it has seen A's tmp
        _fill(tmp, 'b-made-this')                           # B removes A's leftover and writes its own
    finally:
        HS.release_lock(fd)                                 # B's stage ends, its tmp stays (keep/base)
    assert proc.wait(timeout=CLEANER_BOUND_S) == 0
    assert (tmp / 'data' / 'b-made-this').exists()


@renames_only
def test_the_cleaner_removes_the_leftover_when_the_lock_is_free(tmp_path):
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'a-left-this')
    assert _cleaner(_dead_pid(), tmp, _claim(tmp)).wait(timeout=CLEANER_BOUND_S) == 0
    assert not tmp.exists()


@renames_only
def test_the_cleaner_removes_only_through_its_handle(tmp_path):
    """The worker's directory goes through the handle the cleaner inherited, never by
    the tmp's name: a directory made at the path at the cleaner's first removal step
    survives, and the worker's own, moved aside, is emptied all the same."""
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'a-left-this')
    (tmp / 'info.json').write_text('a', encoding='utf-8')
    proc = _cleaner(_dead_pid(), tmp, _claim(tmp), before=_moved_aside_at_the_first_removal())
    assert proc.wait(timeout=CLEANER_BOUND_S) == 0
    assert (tmp / 'made-at-that-moment').exists()
    assert list(Path(f'{tmp}.moved').iterdir()) == []


@renames_only
def test_the_cleaner_leaves_its_directory_once_it_is_the_dataset(tmp_path):
    """The emptying happens only while the handle's directory is still at the tmp's
    path: a directory renamed onto the dataset while the cleaner waited for the lock,
    as a swap renames it, stays whole."""
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'the-dataset')
    looked = tmp_path / 'cleaner-looked'
    own = _claim(tmp)
    fd = HS.stage_lock(target, wait_s=0)
    try:
        proc = _cleaner(_dead_pid(), tmp, own, lock_wait_s=10, before=_told_when_looked(looked))
        assert _soon(looked.exists), 'the cleaner never reached the stage lock'   # it has seen its directory
        os.rename(tmp, target)                              # promoted while the cleaner waits
    finally:
        HS.release_lock(fd)
    assert proc.wait(timeout=CLEANER_BOUND_S) == 0
    assert (target / 'data' / 'the-dataset').exists()


@renames_only
def test_the_cleaner_waits_for_the_lock_exactly_as_long_as_it_is_told(tmp_path):
    """The lock wait is the cleaner's argument (``CLEANUP_LOCK_WAIT_S``, pinned below),
    never a number in its text: told 0 s while the lock is held, it tries once and leaves."""
    target = tmp_path / 'lena-schmidt' / 'omx_f_a'
    target.parent.mkdir(parents=True)
    tmp = HS.tmp_path_of(target, 'sync')
    _fill(tmp, 'a-left-this')
    count = tmp_path / 'lock-attempts'
    own = _claim(tmp)
    fd = HS.stage_lock(target, wait_s=0)
    try:
        proc = _cleaner(_dead_pid(), tmp, own, lock_wait_s=0, before=_counted_lock_opens(count))
        assert proc.wait(timeout=CLEANER_BOUND_S) == 0
    finally:
        HS.release_lock(fd)
    assert count.read_text(encoding='utf-8') == 'x'
    assert (tmp / 'data' / 'a-left-this').exists()


def _never_left_stopped(pid):
    """A cleaner a failed test never let go is killed, never left stopped."""
    if _running(pid):
        os.kill(pid, signal.SIGKILL)


# How long a test waits for a real worker to reach its tmp or to end: >= 2x the whole
# slowest test that runs one (90.6 s beside 48 CPU burners, 2026-12-14).
WORKER_BOUND_S = 190.0


def _holds_entries(directory):
    try:
        return any(Path(directory).iterdir())
    except OSError:
        return False


def _a_ends_by_its_watch(hub, req):
    """Download A — the real worker, its stage held with its tmp written (the wrapper's
    D2_HOLD_CHECK) — is ended by its own watch (the slot changes) and starts its
    cleaner, which the wrapper starts STOPPED: the scheduler may stall it that long.
    Returns its pid and argv. The stage claims its tmp before it writes into it, so a
    tmp with entries is a claimed one; a bare tmp may not be yet."""
    p = subprocess.Popen(child(hub), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True,
                         env=child_env(hub, D2_HOLD_CHECK=1, D2_STOP_CLEANER=1), start_new_session=True)
    p.stdin.write(json.dumps(req) + '\n')
    p.stdin.close()
    tmp = HS.tmp_path_of(req['target_dir'], req['mode'])
    assert _soon(lambda: _holds_entries(tmp), WORKER_BOUND_S)
    hub.token_file.write_text('hf_harnessotherAAAAAAAAAAAAAAAAA', encoding='utf-8')
    out = p.stdout.read()
    p.wait(timeout=WORKER_BOUND_S)
    hub.token_file.write_text(LENA, encoding='utf-8')
    assert 'DL_RESULT::{"ok": false, "code": "token_changed"}' in out, out[-2000:]
    spawned = [json.loads(ln[len('SPAWNED::'):]) for ln in out.splitlines() if ln.startswith('SPAWNED::')]
    assert len(spawned) == 1, out[-2000:]
    return spawned[0]


def _remake(tmp, number):
    """Download B removes A's tmp and makes its own anew at the path, as
    ``hub_sync.download`` does. A file system that hands a freed inode number to the
    next directory of the same parent (ext4 and overlayfs do at once, APFS never) gives
    B's tmp A's old ``number`` whenever it is free, and this B takes it when it can: a
    cleaner that knew A's directory by its number would take B's for it."""
    shutil.rmtree(tmp)
    made = []
    for i in range(64):
        made.append(Path(f'{tmp}.{i}'))
        made[-1].mkdir()
        st = made[-1].stat()
        if (st.st_dev, st.st_ino) == number:
            break
    made.pop().rename(tmp)
    for d in made:
        d.rmdir()
    (tmp / 'data').mkdir()
    (tmp / 'data' / 'b-made-this').write_bytes(b'x' * 1024)


@renames_only
def test_a_stalled_cleaner_never_removes_the_next_downloads_keep_copy(hub, tmp_path):
    """Download A's cleaner, stalled from its start until the next download B of the
    dataset has made and finished its „Beide behalten" copy, leaves that copy. Before
    2026-12-14 the cleaner noted which directory the tmp was only once it ran: it took
    B's copy for A's and removed it, B's stage having let the lock go (with a real keep
    worker as B: its verified copy, 6 of 6)."""
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    shutil.copytree(src, target)
    S.write_record(target, {'v': 1, 'repo_id': 'lena-schmidt/omx_f_a', 'display_name': 'X'})
    req = request(hub, 'lena-schmidt/omx_f_a', target, 'keep', head)
    cleaner, argv = _a_ends_by_its_watch(hub, req)
    tmp = HS.tmp_path_of(target, 'keep')
    a = tmp.stat()
    try:
        fd = HS.stage_lock(target, wait_s=0)                # B: the next keep download's stage
        try:
            _remake(tmp, (a.st_dev, a.st_ino))
        finally:
            HS.release_lock(fd)                             # B's stage ends, its copy stays
        os.kill(cleaner, signal.SIGCONT)                    # the scheduler runs A's cleaner at last
        assert _soon(lambda: not _running(cleaner))
        assert (tmp / 'data' / 'b-made-this').exists()
        assert argv[7:10] == ['30.0', str(S.lock_path(target)), '1.0']   # its waits and the dataset's lock
    finally:
        _never_left_stopped(cleaner)


A_THEN_EXIT = textwrap.dedent('''
    """TEST-ONLY: the watch's exit path, exactly as the watch calls it, of a download A
    whose stage never made its tmp (A still waited for the lock B holds). A process it
    starts is started stopped and named on stdout: the scheduler may stall it."""
    import json, os, signal, subprocess, sys
    from pathlib import Path
    from physical_ai_server.daten import download_worker as W

    class Stopped(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            os.kill(self.pid, signal.SIGSTOP)
            print('SPAWNED::' + json.dumps([self.pid, list(self.args)]), flush=True)

    subprocess.Popen = Stopped
    W._remove_after_exit(Path(sys.argv[1]))
    os._exit(3)
''')


@renames_only
def test_a_cleaner_from_download_a_never_removes_download_bs_tmp(tmp_path):
    """End to end through _remove_after_exit: download B holds the dataset's stage lock
    and writes into the same deterministic tmp while download A ends by its watch before
    its own stage made a tmp. Nothing at the path is A's, so nothing is removed, however
    late a cleaner would run: here B's stage ends (its „Beide behalten" copy stays,
    lock-free) before one could look. Before VA-06 the cleaner removed B's tmp the moment
    A had ended; until 2026-12-14 a cleaner that looked after B's stage removed it."""
    for mode in ('new', 'keep', 'base'):
        target = tmp_path / mode / 'lena-schmidt' / 'omx_f_a'
        target.parent.mkdir(parents=True)
        tmp = HS.tmp_path_of(target, mode)
        fd = HS.stage_lock(target, wait_s=0)
        try:
            _fill(tmp, 'b-is-writing')
            r = subprocess.run([sys.executable, '-c', with_path(A_THEN_EXIT, PKG_PARENT), str(tmp)],
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 3, r.stderr[-2000:]
        finally:
            HS.release_lock(fd)                             # B's stage ends, its tmp stays
        spawned = [json.loads(ln[len('SPAWNED::'):]) for ln in r.stdout.splitlines() if ln.startswith('SPAWNED::')]
        for pid, _argv in spawned:                          # the scheduler runs them at last
            os.kill(pid, signal.SIGCONT)
            assert _soon(lambda: not _running(pid)), mode
        assert (tmp / 'data' / 'b-is-writing').exists(), mode
        assert spawned == [], mode                          # no tmp of its own, no cleaner


@renames_only
def test_a_stage_never_takes_over_a_tmp_it_could_not_clear(hub, tmp_path):
    """A stage claims only a directory it made itself. An old tmp its cleanup could not
    remove (a parent it may not write; on Windows a handle open without
    FILE_SHARE_DELETE) refuses the stage, the student reading the download failure,
    and nothing lands in it: taken over, it could be the directory a stalled earlier
    cleaner holds, which would then empty this stage's copy."""
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    tmp = HS.tmp_path_of(target, 'new')
    _fill(tmp, 'a-left-this')
    r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'new', head), D2_TMP_STAYS=1)
    assert sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob('*')) == ['data', 'data/a-left-this']
    assert r == {'ok': False, 'code': 'tmp_stuck'}
    assert NS.DatenService._download_failure(r) == ('internal', NS.T.DOWNLOAD_FAILED_DE)
    assert not target.exists()


@renames_only
def test_the_cleaners_lock_is_the_stage_lock():
    assert W.CLEANUP_LOCK_WAIT_S == 1.0
    assert HS.STAGE_LOCK_WAIT_S == 1.0
    assert W.CLEANUP_LOCK_WAIT_S == HS.STAGE_LOCK_WAIT_S
    for mode in HS.DOWNLOAD_MODES:
        target = Path('/data/lena-schmidt/omx_f_a')
        assert W._lock_path_of_tmp(HS.tmp_path_of(target, mode)) == S.lock_path(target), mode
    assert set(W._TMP_SUFFIXES) == {HS.tmp_path_of(Path('x'), m).name[1:] for m in HS.DOWNLOAD_MODES}

# ── the supervisor (DatenService's DownloadProcess) ──────────────────────────

def _service(hub, token=LENA):
    node = types.SimpleNamespace(on_recording=False, data_manager=None, hf_api_worker=None, robot_type='omx_f',
                                 get_logger=lambda: types.SimpleNamespace(info=lambda *a: None))
    svc = NS.DatenService(node, root=hub.root, ros=False, start_threads=False, token_reader=lambda: token,
                          secret=b's' * 32)
    svc.download_poll_s = 0.05
    svc._popen = lambda cmd, **k: subprocess.Popen([*cmd[:cmd.index(sys.executable)], *child(hub, cmd[-1])], **k)
    return svc


@pytest.fixture()
def worker_env(hub, monkeypatch):
    for k, v in child_env(hub).items():
        if k != 'HF_HUB_DISABLE_XET':
            monkeypatch.setenv(k, v)
    monkeypatch.delenv('HF_HUB_DISABLE_XET', raising=False)
    return hub


def test_the_supervisor_sets_xet_off_and_a_real_download_succeeds(worker_env, tmp_path, monkeypatch):
    hub = worker_env
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'd2_dl_wrapper')
    svc = _service(hub)
    seen = []
    r = NS.DownloadProcess(svc, request(hub, 'lena-schmidt/omx_f_a', hub.root / 'lena-schmidt/omx_f_a', 'new', head),
                           on_progress=lambda d, t: seen.append((d, t))).run(threading.Event())
    assert r['ok'] and r['xet_disabled'] is True
    assert seen and seen[-1][1] > 0


STUB = textwrap.dedent('''
    """TEST-ONLY stub workers for the supervisor's rules."""
    import json, os, pathlib, sys, time
    req = json.loads(sys.stdin.readline())
    mode = os.environ['D2_STUB']
    target = pathlib.Path(req['target_dir'])
    sys.path.insert(0, os.environ['D2_PKG'])
    from physical_ai_server.data_processing import dataset_sync as S
    if mode == 'heartbeat':
        for i in range(12):
            print('DL_PROGRESS::' + json.dumps({'stage': 'verify', 'done': (i + 1) * 1000}), flush=True)
            time.sleep(0.25)
        print('DL_RESULT::' + json.dumps({'ok': True, 'revision': 'r'}), flush=True)
    elif mode == 'silent':
        time.sleep(30)
        print('DL_RESULT::' + json.dumps({'ok': True, 'revision': 'r'}), flush=True)
    elif mode in ('bar_then_old_result', 'bar_then_worker_result'):
        # snapshot_download's bar on stderr (merged into the same pipe): '\\r' + text, no newline
        sys.stderr.write('\\rFetching 9 files:  22%|\u2588\u2588\u258f       | 2/9 [00:01<00:04,  1.60it/s]')
        sys.stderr.flush()
        if mode == 'bar_then_old_result':                   # the line as the worker printed it before V1-1
            print('DL_RESULT::' + json.dumps({'ok': False, 'code': 'token_changed'}), flush=True)
        else:                                               # the worker's own print
            from physical_ai_server.daten import download_worker as DW
            DW._say(DW.RESULT_PREFIX, {'ok': False, 'code': 'token_changed'})
        sys.exit(3)
    elif mode == 'between_renames':
        tmp = pathlib.Path(f'{target}.tmp_sync'); (tmp / 'meta').mkdir(parents=True)
        (tmp / 'meta' / 'info.json').write_text('new')
        S.write_json_atomic(S.record_next_path(target), {'record': {'v': 1, 'repo_id': 'x/y', 'hub_sha': 'new'},
                                                         'tmp': '.tmp_sync', 'bak': '.bak_sync'})
        target.rename(f'{target}.bak_sync')
        time.sleep(60)
    elif mode == 'before_first_rename':
        tmp = pathlib.Path(f'{target}.tmp_sync'); (tmp / 'meta').mkdir(parents=True)
        (tmp / 'meta' / 'info.json').write_text('new')
        S.write_json_atomic(S.record_next_path(target), {'record': {'v': 1, 'repo_id': 'x/y', 'hub_sha': 'new'},
                                                         'tmp': '.tmp_sync', 'bak': '.bak_sync'})
        time.sleep(60)
    elif mode == 'writes_until_it_ends':            # as snapshot_download's thread pool, in a stage of hub_sync.download
        import threading
        from physical_ai_server.data_processing import hub_sync as HS
        lock = HS.stage_lock(target)
        tmp = HS.tmp_path_of(target, 'new')
        HS.begin_build(tmp)

        def write(k):
            folder = tmp / 'data' / f'chunk-{k:03d}'
            folder.mkdir(parents=True)
            with open(folder / 'open.incomplete', 'wb') as unfinished:
                for i in range(10 ** 9):
                    unfinished.write(b'x' * 4096)
                    (folder / f'file-{i:05d}.parquet').write_bytes(b'x' * 4096)
                    time.sleep(0.001)
        for k in range(8):
            threading.Thread(target=write, args=(k,), daemon=True).start()
        time.sleep(60)
    elif mode == 'stage_before_first_rename':       # as hub_sync.download: its lock, a tmp made anew
        import shutil
        from physical_ai_server.data_processing import hub_sync as HS
        lock = HS.stage_lock(target)
        tmp = pathlib.Path(f'{target}.tmp_sync'); shutil.rmtree(tmp, ignore_errors=True)
        (tmp / 'meta').mkdir(parents=True)
        (tmp / 'meta' / 'info.json').write_text('new')
        S.write_json_atomic(S.record_next_path(target), {'record': {'v': 1, 'repo_id': 'x/y', 'hub_sha': 'new'},
                                                         'tmp': '.tmp_sync', 'bak': '.bak_sync'})
        time.sleep(60)
''')


def _stub_process(hub, monkeypatch, mode, target, stall_s=60.0, nice=True):
    (hub.env.wrap / 'd2_stub_worker.py').write_text(STUB, encoding='utf-8')
    monkeypatch.setattr(NS, 'DOWNLOAD_WORKER_MODULE', 'd2_stub_worker')
    monkeypatch.setenv('FAKEHUB_ROOT', str(hub.env.hub_root))
    monkeypatch.setenv('D2_STUB', mode)
    monkeypatch.setenv('D2_PKG', str(PKG_PARENT))
    svc = _service(hub)
    svc.download_stall_s = stall_s
    if not nice:                                    # the supervisor's command without its `nice -n 10`
        svc._popen = lambda cmd, **kwargs: subprocess.Popen(child(hub, cmd[-1]), **kwargs)
    req = request(hub, 'x/y', target, 'sync', 'r')
    return svc, NS.DownloadProcess(svc, req)


def test_a_check_slower_than_the_stall_survives_on_its_heartbeats(hub, tmp_path, monkeypatch):
    target = hub.root / 'lena-schmidt/omx_f_a'
    svc, proc = _stub_process(hub, monkeypatch, 'heartbeat', target, stall_s=2.0)      # a slow start is silence too
    assert proc.run(threading.Event()) == {'ok': True, 'revision': 'r'}
    svc, proc = _stub_process(hub, monkeypatch, 'silent', target, stall_s=2.0)
    assert proc.run(threading.Event()) == {'ok': False, 'code': 'stalled'}


def test_the_heartbeats_go_on_while_a_download_is_flushed(hub, tmp_path):
    """A slow disk may need as long as a stall for a big dataset, and nothing arrives meanwhile: every file on the disk is
    one more heartbeat, each another number than the one before."""
    head, _ = seed(hub, 'omx_f_a', tmp_path)
    r = subprocess.run(child(hub), input=json.dumps(request(
        hub, 'lena-schmidt/omx_f_a', hub.root / 'lena-schmidt/omx_f_a', 'new', head)) + '\n',
        text=True, capture_output=True, env=child_env(hub, D2_SAY_FLUSHED=1), timeout=120)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith(('FLUSHED::', 'DL_PROGRESS::'))]
    flush = lines[next(n for n, ln in enumerate(lines) if ln.startswith('FLUSHED::')):]
    beats = [json.loads(ln[len('DL_PROGRESS::'):])['done'] for ln in lines if '"done"' in ln]
    assert len(flush) >= 12 and all(ln.startswith(('FLUSHED::', 'DL_PROGRESS::')[n % 2]) for n, ln in enumerate(flush)), flush
    assert beats == sorted(set(beats)), beats


def test_a_result_printed_into_an_unfinished_progress_bar_is_the_result(hub, tmp_path, monkeypatch):
    """V1-1: the worker's watch printed its result while the hub library's
    progress bar stood unfinished on the merged pipe (``<bar>DL_RESULT::{...}``
    on one line); the supervisor read no result and reported ``internal``. The
    supervisor finds the marker anywhere in the line, and the worker starts it
    on a line of its own: each alone keeps the result."""
    target = hub.root / 'lena-schmidt/omx_f_a'
    for mode in ('bar_then_old_result', 'bar_then_worker_result'):
        svc, proc = _stub_process(hub, monkeypatch, mode, target)
        assert proc.run(threading.Event()) == {'ok': False, 'code': 'token_changed'}, mode


@renames_only
def test_a_download_first_settles_an_edit_that_was_cut_off(hub, tmp_path):
    """Between its two renames an edit leaves only the backup: the card is „Nur online“ then, and loading that one would
    have taken the takes that are nowhere else."""
    head, src = seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    for mode, seen, code in (('new', None, 'exists'), ('replace', 'what the page showed', 'stale')):
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(src, f'{target}.bak_edit')
        (Path(f'{target}.bak_edit') / 'meta' / 'only here.txt').write_text('x', encoding='utf-8')
        r = run_worker(hub, request(hub, 'lena-schmidt/omx_f_a', target, mode, head, meta_digest=seen))
        assert (r['ok'], r['code']) == (False, code)
        assert (target / 'meta' / 'only here.txt').exists() and not Path(f'{target}.bak_edit').exists()


def _old_copy(target):
    (target / 'meta').mkdir(parents=True)
    (target / 'meta' / 'info.json').write_text('old', encoding='utf-8')
    S.write_record(target, {'v': 1, 'repo_id': 'lena-schmidt/omx_f_a', 'hub_sha': 'old'})
    S.session_marker_path(target).write_text('{}', encoding='utf-8')


def _kill_when(proc, pred):
    cancel = threading.Event()

    def watch():
        deadline = time.monotonic() + 30
        while not pred() and time.monotonic() < deadline:
            time.sleep(0.02)
        cancel.set()
    threading.Thread(target=watch, daemon=True).start()
    return proc.run(cancel)


def test_a_worker_killed_while_it_writes_leaves_nothing(hub, tmp_path, monkeypatch):
    """On Windows, which has no cleaner, the supervisor alone clears what the worker's threads wrote and held open
    until they ended with it (C5-08; ``test_the_tmp_goes_although_the_writers_run_until_the_exit`` is POSIX's half)."""
    target = hub.root / 'lena-schmidt/omx_f_a'
    for _ in range(3):
        svc, proc = _stub_process(hub, monkeypatch, 'writes_until_it_ends', target)
        r = _kill_when(proc, lambda: len([p for p in _left_of(target) if p.endswith('.parquet')]) > 40)
        assert r == {'ok': False, 'code': 'cancelled'}
        assert _left_of(target) == []


@renames_only
def test_a_kill_between_the_renames_is_recovered_at_once(hub, tmp_path, monkeypatch):
    target = hub.root / 'lena-schmidt/omx_f_a'
    _old_copy(target)
    svc, proc = _stub_process(hub, monkeypatch, 'between_renames', target)
    r = _kill_when(proc, lambda: Path(f'{target}.bak_sync').exists() and not target.exists())
    assert r == {'ok': False, 'code': 'cancelled'}
    assert (target / 'meta/info.json').read_text(encoding='utf-8') == 'old'
    assert S.read_record(target)['hub_sha'] == 'old'
    assert not Path(f'{target}.bak_sync').exists() and not S.record_next_path(target).exists()
    assert not Path(f'{target}.tmp_sync').exists()


@renames_only
def test_a_kill_before_the_first_rename_keeps_the_old_copy_its_record_and_its_marker(hub, tmp_path, monkeypatch):
    target = hub.root / 'lena-schmidt/omx_f_a'
    _old_copy(target)
    svc, proc = _stub_process(hub, monkeypatch, 'before_first_rename', target)
    r = _kill_when(proc, lambda: S.record_next_path(target).exists())
    assert r == {'ok': False, 'code': 'cancelled'}
    assert (target / 'meta/info.json').read_text(encoding='utf-8') == 'old'
    assert S.read_record(target)['hub_sha'] == 'old'
    assert S.session_marker_path(target).exists()
    assert not S.record_next_path(target).exists()
    assert sorted(p.name for p in target.parent.iterdir()) == sorted(
        ['omx_f_a', 'omx_f_a.sync.json', 'omx_f_a.session.json', '.omx_f_a.lock'])


@renames_only
def test_a_stalled_cleaner_never_spoils_the_recovery_of_a_killed_download(hub, tmp_path, monkeypatch):
    """U-1 with download A's cleaner stalled until the next sync download B of the
    dataset has made its tmp and written its next record, and B killed before its first
    rename: recovery keeps the old copy, its record and its crash marker. Before
    2026-12-14 the cleaner took B's tmp for A's and removed it once the kill freed the
    lock, and recovery read the missing tmp as a finished swap: it promoted B's record
    onto the old copy and dropped the marker."""
    seed(hub, 'omx_f_a', tmp_path)
    target = hub.root / 'lena-schmidt/omx_f_a'
    _old_copy(target)
    cleaner, _argv = _a_ends_by_its_watch(hub, request(hub, 'lena-schmidt/omx_f_a', target, 'sync', None))
    try:
        # B's priority is not what this test is about: beside 48 CPU busy loops a nice-10
        # start took up to 6 minutes (2026-12-14), so B starts without the supervisor's nice.
        svc, proc = _stub_process(hub, monkeypatch, 'stage_before_first_rename', target, nice=False)
        assert _soon(S.record_next_path(target).exists, WORKER_BOUND_S)
        real = HS.stage_lock

        def after_the_cleaner(*args, **kwargs):             # the scheduler runs A's cleaner first
            assert _soon(lambda: not _running(cleaner))
            return real(*args, **kwargs)
        monkeypatch.setattr(HS, 'stage_lock', after_the_cleaner)
        os.kill(cleaner, signal.SIGCONT)
        assert _kill_when(proc, lambda: True) == {'ok': False, 'code': 'cancelled'}
        assert (target / 'meta/info.json').read_text(encoding='utf-8') == 'old'
        assert S.read_record(target)['hub_sha'] == 'old'
        assert S.session_marker_path(target).exists()
        assert not S.record_next_path(target).exists()
    finally:
        _never_left_stopped(cleaner)
