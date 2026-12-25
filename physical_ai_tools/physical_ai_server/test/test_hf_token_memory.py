#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Hugging Face token in memory (spec C, C5-06): the native app's slot, its hand-over to each child, and that no
file ever holds it.

The children are real processes with the unchanged ``huggingface_hub``, the Hub is one on 127.0.0.1 that speaks HTTP
(``loopback_hub.py``), so what a request carried is read from the wire. LeRobot, which CI's Python lacks, is stood in
for only where it is missing. The whole app - the robot tier, its page's wire, the upload through ``hf_xet`` - runs in
``native/tests/test_token_in_memory.py``.
"""

from __future__ import annotations

import contextlib
import http.client
import importlib.util
import json
from pathlib import Path
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types

import pytest

pytest.importorskip('huggingface_hub')
pytest.importorskip('httpx')
pytest.importorskip('av')
pytest.importorskip('pyarrow')

from child_path import with_path  # noqa: E402
from daten_timeout import per_test_time_limit  # noqa: E402,F401
from huggingface_hub import constants  # noqa: E402
from huggingface_hub.errors import LocalTokenNotFoundError  # noqa: E402
import loopback_hub  # noqa: E402
from loopback_hub import LENA, MAX  # noqa: E402
from physical_ai_server.daten import contract as C  # noqa: E402
from physical_ai_server.daten import link_tokens as LT  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import hf_errors  # noqa: E402
from physical_ai_server.data_processing import hf_token_crypto  # noqa: E402
from physical_ai_server.data_processing import hf_token_store as store  # noqa: E402
from physical_ai_server.utils import platform_compat  # noqa: E402
from test_v3_surgery_layout import build_dataset  # noqa: E402

TEST_TIMEOUT_S = 240.0
PKG_PARENT = Path(__file__).resolve().parents[1]
REPO = 'lena-schmidt/omx_f_a'
STARTS_S = 120.0                     # a child was up in 0.6 s on a workstation
SOON_S = 1.0                         # acceptance 8
ENDED_S = 10.0                       # 0.3 s here; Windows gives a killed worker's lock back in its own time


@pytest.fixture()
def memory(monkeypatch):
    """This process holds the slot, as the robot tier does; empty before and after."""
    monkeypatch.setenv(store.MEMORY_ENV, '1')
    monkeypatch.delenv(store.PATH_ENV, raising=False)
    monkeypatch.setattr(store, '_followers', [])
    store.take('')
    yield store
    store.take('')


@pytest.fixture()
def hub(tmp_path):
    (tmp_path / 'hub').mkdir()
    with loopback_hub.server(tmp_path / 'hub') as running:
        yield running


@pytest.fixture()
def app(tmp_path, hub, memory, monkeypatch):
    """The folders the app may write, with somebody's own token where the library keeps one, and the environment the
    station hands down."""
    home = tmp_path / 'app'
    for name in ('hf', 'datasets/lena-schmidt', 'temp', 'home'):
        (home / name).mkdir(parents=True)
    (home / 'hf' / 'token').write_text(MAX, encoding='utf-8')       # an `hf auth login` of another person
    cache = tempfile.mkdtemp()                       # a short folder, as the station's: its path comes twice in a lock's name
    changes = {'HF_ENDPOINT': hub.endpoint, 'HF_HOME': home / 'hf', 'HF_DATASETS_CACHE': cache, 'HF_HUB_DISABLE_TELEMETRY': '1',
               'EDUBOTICS_DATA_ROOT': home / 'datasets', 'TMPDIR': home / 'temp', 'TEMP': home / 'temp',
               'TMP': home / 'temp', 'HOME': home / 'home', 'USERPROFILE': home / 'home'}
    for name, value in changes.items():
        monkeypatch.setenv(name, str(value))
    for name in ('HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN', 'HF_HUB_OFFLINE'):
        monkeypatch.delenv(name, raising=False)
    yield types.SimpleNamespace(home=home, root=home / 'datasets', hub=hub, folders=(home, Path(cache)),
                                target=home / 'datasets' / 'lena-schmidt' / 'omx_f_a')
    shutil.rmtree(cache, ignore_errors=True)


def seed(hub, tmp_path, private=True):
    """A private dataset of Lena's on the Hub; its head."""
    return hub.store.put_tree(REPO, build_dataset(tmp_path / 'src' / 'omx_f_a', lengths=(20, 21)), private=private)


def python(code, *args):
    return [sys.executable, '-X', 'utf8', '-I', '-c', with_path(code, PKG_PARENT), *map(str, args)]


# The real worker; where LeRobot is not installed its last look at the finished copy is stood in for.
WORKER = '''
import importlib.util, sys, types
if importlib.util.find_spec('lerobot') is None:
    local = sys.modules['physical_ai_server.data_processing.lerobot_local'] = types.ModuleType('lerobot_local')
    local.LeRobotDataset = lambda *a, **k: None
from huggingface_hub import constants
print('GUARD', constants.HF_HUB_DISABLE_IMPLICIT_TOKEN, flush=True)
from physical_ai_server.daten import download_worker
sys.exit(download_worker.main())
'''


def request_of(app, head, mode='new'):
    return {'repo_id': REPO, 'revision': head, 'target_dir': str(app.target), 'mode': mode, 'display_name': None,
            'robot_type': 'omx_f', 'token_fp': store.fingerprint(LENA), 'private': None, 'meta_digest': None}


def worker_says(app, *lines):
    """The real download worker handed ``lines``: its result and everything it wrote."""
    done = subprocess.run(python(WORKER), input=''.join(line + '\n' for line in lines), text=True,
                          capture_output=True, encoding='utf-8', timeout=STARTS_S)
    results = [NS.parse_marked(line, NS.DL_RESULT) for line in done.stdout.splitlines()]
    return next((r for r in results if r), None), done.stdout + done.stderr


# ── the slot ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('value', ['1', 'on', 'Yes', 'TRUE', '0', '', 'off', ' 1', 'memory', None])
def test_the_slot_is_memory_exactly_where_the_library_looks_for_no_token(value):
    """One variable for both, read as the library reads it: were they two, a file slot beside a library that looks for
    nothing would make every call anonymous."""
    environ = {} if value is None else {store.MEMORY_ENV: value}
    assert store.in_memory(environ) == constants._is_true(value)
    assert store.accepts(environ) == store.in_memory(environ)


def test_what_is_written_is_read_and_no_file_is_touched(memory, tmp_path, monkeypatch):
    monkeypatch.setenv(store.PATH_ENV, str(tmp_path / 'slot' / 'token'))      # even where a path is named
    assert store.accepts() and store.token_path() is None and store.read() is None
    assert store.state_payload(1, False)['present'] is False
    store.write(LENA)
    assert store.read() == LENA
    assert store.state_payload(2, False) == {'v': 1, 'seq': 2, 'accepts': True, 'present': True,
                                             'fp': store.fingerprint(LENA), 'busy': False}
    for bad in ('', 'hf_short', LENA + '\n', None):
        with pytest.raises(ValueError):
            store.write(bad)
    assert store.read() == LENA
    assert store.clear() is True and store.clear() is False and store.read() is None
    assert list(tmp_path.iterdir()) == []


def test_a_follower_hears_every_change_in_its_order(memory):
    heard = []
    store.follow(heard.append)
    store.write(LENA)
    store.write(MAX)
    store.clear()
    assert heard == [LENA, MAX, None]


def test_two_changes_at_once_are_told_in_the_order_they_were_made(memory):
    """Else the last a child hears could be the student who has just signed out."""
    heard, telling, go_on = [], threading.Event(), threading.Event()

    def push(token):
        if token == LENA:
            telling.set()
            go_on.wait(STARTS_S)
        heard.append(token)
    store.follow(push)
    changes = [threading.Thread(target=store.write, args=(token,), daemon=True) for token in (LENA, MAX)]
    changes[0].start()
    assert telling.wait(STARTS_S)
    changes[1].start()
    changes[1].join(0.2)
    assert heard == []                                    # the second waits for the first
    go_on.set()
    [change.join(STARTS_S) for change in changes]
    assert heard == [LENA, MAX] and store.read() == MAX


@pytest.mark.parametrize('line, holds', [(LENA, LENA), (LENA + '\r\n', LENA), ('\n', None), ('', None), (None, None),
                                         ('hf_x', None), ('Bearer ' + LENA, None)])
def test_a_child_holds_what_it_was_handed_and_nothing_else(memory, line, holds):
    store.take(MAX)
    store.take(line)
    assert store.read() == holds


def test_a_process_that_holds_the_token_stays_out_of_windows_crash_reports(memory, monkeypatch):
    """A crash report is a file with the process's memory in it, and may go to Microsoft."""
    import ctypes

    assert platform_compat.WER_FAULT_REPORTING_FLAG_NOHEAP == 1        # werapi.h
    if platform_compat.WINDOWS:
        store.take(LENA)
        flags = ctypes.c_uint32()
        kernel32 = ctypes.WinDLL('kernel32')
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        assert kernel32.WerGetFlags(ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(flags)) == 0
        assert flags.value & 1
        return
    asked = []
    monkeypatch.setattr(platform_compat, 'WINDOWS', True)
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name: types.SimpleNamespace(
        WerSetFlags=lambda flags: asked.append((name, flags))), raising=False)
    store.take('')
    assert asked == []
    store.take(LENA)
    store.write(MAX)
    assert asked == [('kernel32', 1)] * 2


# ── whose token a call carries ─────────────────────────────────────────────────

def test_a_client_carries_the_slots_token_or_says_none(memory, monkeypatch):
    assert store.hub_api().token is False
    store.write(LENA)
    assert store.hub_api().token == LENA and store.hub_api(MAX).token == MAX
    monkeypatch.delenv(store.MEMORY_ENV)             # the images: the library reads its file at every request
    assert store.hub_api().token is None and store.hub_api(MAX).token == MAX


def test_without_a_token_a_whoami_fails_as_it_does_in_the_images(memory):
    """The recorder tells „no token“ from „a refused one“ by this class; the library's own answer to ``token=False``
    is a ValueError."""
    with pytest.raises(LocalTokenNotFoundError) as none:
        store.account_of(store.hub_api())
    assert hf_errors.classify_hf_error(none.value) == 'auth'
    with pytest.raises(ValueError):
        store.hub_api().whoami()


ASKS = '''
import sys
from huggingface_hub import HfApi, constants
from physical_ai_server.data_processing import hf_token_store as store
assert constants.HF_HUB_DISABLE_IMPLICIT_TOKEN is True
store.take(sys.argv[1])
api = store.hub_api() if sys.argv[2] == 'ours' else HfApi()
try:
    print(store.account_of(api))
except Exception as e:
    print(type(e).__name__)
'''


def test_nobody_acts_as_whoever_logged_in_on_this_pc(app):
    """The library's guard does not hold ``whoami`` back: called with no token it reads the PC's own file and acts as
    that person. The package's one client never lets it."""
    def says(token, whose):
        done = subprocess.run(python(ASKS, token, whose), capture_output=True, text=True, timeout=STARTS_S)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()
    assert says('', 'the library') == 'max-weber'
    app.hub.requests.clear()
    assert says('', 'ours') == 'LocalTokenNotFoundError' and app.hub.requests == []
    assert says(LENA, 'ours') == 'lena-schmidt'
    assert [token for *_, token in app.hub.requests] == [LENA]


def test_with_the_file_slot_the_library_reads_the_file_at_every_request(app, monkeypatch):
    """The images and the Orange Pi, as ever: one client, and each of its requests carries what the file holds then."""
    slot = app.home / 'slot'
    monkeypatch.delenv(store.MEMORY_ENV)
    monkeypatch.setenv(store.PATH_ENV, str(slot))
    code = '''
import sys
from physical_ai_server.data_processing import hf_token_store as store
api = store.hub_api()
for token in sys.argv[1:]:
    store.write(token)
    print(store.account_of(api))
store.clear()
try:
    store.account_of(api)
except Exception as e:
    print(type(e).__name__)
'''
    done = subprocess.run(python(code, LENA, MAX), capture_output=True, text=True, timeout=STARTS_S)
    assert done.stdout.split() == ['lena-schmidt', 'max-weber', 'LocalTokenNotFoundError'], done.stderr
    assert [token for *_, token in app.hub.requests] == [LENA, MAX]


# ── the download worker ────────────────────────────────────────────────────────

def test_no_file_holds_the_token(app, tmp_path):
    """Acceptance 1 and 5 for a download: a private dataset arrives, every request carried the student's token, and
    neither a file nor a word of the worker holds it; the same after one that fails."""
    head = seed(app.hub, tmp_path)
    result, said = worker_says(app, json.dumps(request_of(app, head)), LENA)
    assert result and result['ok'] is True, said
    assert 'GUARD True' in said
    assert (P.live_dir(app.target) / 'meta' / 'info.json').is_file()
    assert {token for *_, token in app.hub.asked(REPO)} == {LENA}
    assert loopback_hub.names_holding(LENA, *app.folders) == [] and LENA not in said

    app.hub.store.put_tree(REPO, tmp_path / 'src' / 'omx_f_a', private=True, title='again')
    (app.hub.store.ROOT / 'faults.json').write_text(json.dumps([{'op': '*', 'kind': '503', 'times': None}]))
    result, said = worker_says(app, json.dumps(request_of(app, None, mode='sync')), LENA)
    assert result == {'ok': False, 'code': 'unreachable'}, said
    assert loopback_hub.names_holding(LENA, *app.folders) == [] and LENA not in said


@pytest.mark.parametrize('second_line', [None, '', MAX, 'hf_short'], ids=['none', 'empty', 'another', 'broken'])
def test_a_worker_without_the_students_token_asks_nobody(app, tmp_path, second_line):
    """Acceptance 2: it never falls back, neither to the PC's own token nor to no token."""
    head = seed(app.hub, tmp_path)
    lines = [json.dumps(request_of(app, head))] + ([] if second_line is None else [second_line])
    result, said = worker_says(app, *lines)
    assert result == {'ok': False, 'code': 'token_changed'}, said
    assert app.hub.requests == [] and not app.target.exists()


def service(app):
    """The node's Daten service over ``app``, its workers the real ones."""
    node = types.SimpleNamespace(on_recording=False, data_manager=None, hf_api_worker=None, robot_type='omx_f',
                                 get_logger=lambda: types.SimpleNamespace(info=lambda *a: None))
    svc = NS.DatenService(node, root=app.root, ros=False, start_threads=False, secret=b's' * 32,
                          account_resolver=lambda: ['lena-schmidt'])
    svc.started = []

    def popen(command, **options):
        process = subprocess.Popen([*command[:command.index(sys.executable)], *python(WORKER)], **options)
        svc.started.append((process, options.get('env')))
        return process
    svc._popen = popen
    return svc


def job_of(svc, job_id):
    return next(j for j in svc.state_payload()['jobs'] if j['job_id'] == job_id)


def download(svc, head):
    out = svc.command('download', json.dumps({'repo_id': REPO, 'revision': head, 'target': REPO, 'mode': 'new'}))
    assert out['success'], out
    return out['result']['job_id']


def ends(svc, job_id, within=STARTS_S):
    end = time.monotonic() + within
    while time.monotonic() < end:
        job = job_of(svc, job_id)
        if job['state'] != 'running':
            return job
        time.sleep(0.02)
    raise AssertionError(f'the job still runs: {job}')


def test_the_node_hands_its_download_the_token_and_nothing_else_shows_it(app, tmp_path):
    head = seed(app.hub, tmp_path)
    store.write(LENA)
    svc = service(app)
    assert ends(svc, download(svc, head))['state'] == 'done'
    assert {token for *_, token in app.hub.asked(REPO)} == {LENA}
    ((process, env),) = svc.started
    assert LENA not in json.dumps(process.args) and LENA not in json.dumps(env) and env[store.MEMORY_ENV] == '1'
    assert loopback_hub.names_holding(LENA, *app.folders) == []


@pytest.mark.parametrize('to', [None, MAX], ids=['signed out', 'another student'])
def test_a_token_that_changes_ends_the_running_download(app, tmp_path, to):
    """Acceptance 8. The node owns the slot, so its own look at it ends the worker, whose copy of the token goes with
    it; nothing of the next student's is fetched as the one before."""
    head = seed(app.hub, tmp_path)
    store.write(LENA)
    svc = service(app)
    app.hub.held.set()
    job_id = download(svc, head)
    while not app.hub.holding.wait(0.05):
        assert job_of(svc, job_id)['state'] == 'running', job_of(svc, job_id)
    changed = time.monotonic()
    store.write(to) if to else store.clear()
    job = ends(svc, job_id)
    assert job['code'] == 'token_changed' and time.monotonic() - changed < ENDED_S
    ((process, _),) = svc.started
    assert process.poll() is not None
    app.hub.held.clear()
    assert not list(app.target.rglob('info.json'))
    assert loopback_hub.names_holding(LENA, *app.folders) == []


# ── the Daten sidecar ──────────────────────────────────────────────────────────

SIDECAR = '''
import sys
from physical_ai_server.daten import http_server
sys.exit(http_server.main(sys.argv[1:]))
'''


@contextlib.contextmanager
def sidecar(first_token):
    """The real sidecar as the robot tier starts it; ``say(token)`` writes its next line, ``library()`` asks it."""
    internal, link = secrets.token_urlsafe(32), b'l' * 32
    child = subprocess.Popen(python(SIDECAR, '--host', '127.0.0.1', '--port', '0', '--native'), text=True,
                             encoding='utf-8', stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def say(line):
        child.stdin.write(line + '\n')
        child.stdin.flush()

    try:
        for line in (internal, LT.secret_line(link), first_token):
            say(line)
        too_late = threading.Timer(STARTS_S, child.kill)     # one that never gets ready ends the test, not the run
        too_late.start()
        ready = child.stdout.readline()
        too_late.cancel()
        assert ready.startswith('READY '), f'no READY within {STARTS_S:.0f} s: {child.stderr.read()}'

        def library():
            conn = http.client.HTTPConnection('127.0.0.1', int(ready.split()[1]), timeout=STARTS_S)
            try:
                conn.request('GET', f"{C.API_PREFIX}/lib/{LT.mint(link, LT.LIB_SCOPE)}/library?ns=lena-schmidt&hub=1",
                             headers={'X-EduBotics-Internal': internal})
                return json.loads(conn.getresponse().read())['hub']
            finally:
                conn.close()
        yield types.SimpleNamespace(say=say, library=library, process=child)
    finally:
        child.kill()
        with contextlib.suppress(OSError):
            child.stdin.close()
        said = child.stdout.read() + child.stderr.read()
        child.wait(STARTS_S)
        child.stdout.close()
        child.stderr.close()
        assert LENA not in said and MAX not in said


def soon(ask, want):
    end = time.monotonic() + SOON_S
    while (got := ask()) != want and time.monotonic() < end:
        time.sleep(0.02)
    return got


def test_the_sidecar_reads_the_hub_as_whoever_the_tier_says(app, tmp_path):
    """Acceptance 8: a line on its open stdin is the token now. Empty: nobody is signed in, and it asks nothing."""
    seed(app.hub, tmp_path)
    with sidecar(LENA) as running:
        hub = running.library()                             # its first question, right after READY
        assert (hub['state'], hub['account'], [e['id'] for e in hub['entries']]) == ('ok', 'lena-schmidt', [REPO])
        running.say('')
        assert soon(lambda: running.library()['state'], 'no_token') == 'no_token'
        app.hub.requests.clear()
        assert running.library()['state'] == 'no_token' and app.hub.requests == []
        running.say(MAX)
        assert soon(lambda: running.library()['account'], 'max-weber') == 'max-weber'
        assert running.library()['entries'] == []           # Lena's private dataset is not his
        running.process.stdin.close()                       # the tier is gone
        assert soon(lambda: running.library()['state'], 'no_token') == 'no_token'
    assert None not in {token for *_, token in app.hub.requests}
    assert loopback_hub.names_holding(LENA, *app.folders) == []


def test_the_sidecar_is_ready_only_once_it_knows_who_asks(memory, monkeypatch):
    """Its first answer would else be „nobody is signed in“ to a student who is."""
    from physical_ai_server.daten import http_server

    ended = threading.Event()

    class SlowPipe:
        lines = [secrets.token_urlsafe(32), LT.secret_line(b'l' * 32), LENA]

        def readline(self):
            if len(self.lines) == 1:
                time.sleep(0.3)
            if not self.lines:
                ended.wait(STARTS_S)
                return ''
            return self.lines.pop(0) + '\n'
    monkeypatch.setattr(sys, 'stdin', SlowPipe())
    monkeypatch.setattr(LT, '_process_secret', None)
    monkeypatch.setattr(http_server, 'load_modules', lambda: (None, types.SimpleNamespace(
        install_client_factory=lambda bound: None)))
    held = []

    def make_server(*args, **options):
        held.append(store.read())
        raise InterruptedError
    monkeypatch.setattr(http_server, 'make_server', make_server)
    try:
        with pytest.raises(InterruptedError):
            http_server.main(['--native'])
    finally:
        ended.set()
    assert held == [LENA]


# ── the Hugging Face worker ────────────────────────────────────────────────────

@pytest.fixture()
def worker_module(monkeypatch):
    """``hf_api_worker`` without the recorder it imports, which needs ROS and LeRobot: ``seen`` is the token each
    task found."""
    seen = []
    recorder = types.ModuleType('physical_ai_server.data_processing.data_manager')
    recorder.DataManager = types.SimpleNamespace(
        set_progress_queue=lambda q: None, _last_hf_failure_reason_de=None, _last_upload_extras=None,
        **{f'{kind}_huggingface_repo{end}': lambda **k: seen.append(store.read())
           for kind, end in (('upload', ''), ('get', '_list'))})
    monkeypatch.setitem(sys.modules, recorder.__name__, recorder)
    path = PKG_PARENT / 'physical_ai_server' / 'data_processing' / 'hf_api_worker.py'
    spec = importlib.util.spec_from_file_location('_hf_api_worker_with_a_token', str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.seen = seen
    return module


def node_side(W):
    """The node's half of the worker, its process never started."""
    ours = W.HfApiWorker()
    ours.input_queue, ours.process = queue.Queue(), types.SimpleNamespace(is_alive=lambda: True)
    return ours


def test_the_worker_holds_the_token_only_while_it_works_for_it(memory, worker_module):
    """Acceptance 8 for the upload worker: the token comes with the request that needs it and goes when that is done,
    so a change reaches the next one and a student who signed out is in no idle process."""
    W = worker_module
    ours = node_side(W)
    ask = {'mode': 'upload', 'repo_id': REPO, 'repo_type': 'dataset', 'local_dir': '/d', 'private': True}
    for token in (LENA, MAX, None):
        store.write(token) if token else store.clear()
        assert ours.send_request(ask) and ours.is_busy()
        ours.is_processing = False                        # as when its result is read
    assert ours.current_task == ask, 'what the node keeps and shows names no token'
    handed, answers = list(ours.input_queue.queue), queue.Queue()
    assert [r['hf_token'] for r in handed] == [LENA, MAX, None]

    idle = threading.Event()

    class Requests(queue.Queue):
        def get(self, timeout=None):
            if self.empty():
                idle.held = store.read()
                idle.set()
            return super().get(timeout=timeout)
    requests = Requests()
    for request in handed[:2]:
        requests.put(request)
    loop = threading.Thread(target=W.HfApiWorker._worker_process_loop, args=(requests, answers, queue.Queue()))
    loop.start()
    try:
        assert idle.wait(STARTS_S) and idle.held is None
    finally:
        requests.put(None)
        loop.join(STARTS_S)
    assert W.seen == [LENA, MAX] and store.read() is None


def test_with_the_file_slot_the_worker_is_asked_as_ever(monkeypatch, worker_module):
    monkeypatch.delenv(store.MEMORY_ENV, raising=False)
    ours = node_side(worker_module)
    ask = {'mode': 'upload', 'repo_id': REPO}
    assert ours.send_request(ask) and ours.input_queue.get() is ask and 'hf_token' not in ask


# ── the robot's public key ─────────────────────────────────────────────────────

def test_the_key_file_lies_under_the_user_root(tmp_path, monkeypatch):
    """Where the station serves it from (``GET /api/system/robot-key``); it makes the folder, the node only fills it."""
    monkeypatch.setenv('EDUBOTICS_DATA_ROOT', str(tmp_path / 'datasets'))
    key = hf_token_crypto.RobotKey.generate()
    assert hf_token_crypto.write_key_file(key) is False
    folder = tmp_path / 'run' / 'robot-key'
    folder.mkdir(parents=True)
    assert hf_token_crypto.write_key_file(key) is True
    assert json.loads((folder / 'hf_token_key.json').read_text(encoding='utf-8'))['kid'] == key.kid
