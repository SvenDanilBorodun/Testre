#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The child of ``test_who_sees_it.py``: ``who_sees_it.py <folder> images|generations`` prints one JSON line per way, also
for one that ends with an error, and goes on.

A process of its own, because the stand-in for the Hub (``robotis_ai_setup/tests/test_hub_sync_upload.py``) goes into the
real client's transport. Everything between the student and that wire is the product's: the recorder with LeRobot, the
node's hand-over, the worker's call, Daten's commands and edits, and the question the upload dialog asks.
"""

import ast
import contextlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import types

HERE = Path(__file__).resolve().parent
logging.disable(logging.CRITICAL)
# The repository, or in the image the folder that both test folders are mounted into (``docker-publish.yml::smoke-test``).
REPO = next(p for p in HERE.parents if (p / 'robotis_ai_setup' / 'tests' / 'test_hub_sync_upload.py').is_file())
HARNESS = REPO / 'robotis_ai_setup' / 'tests' / 'test_hub_sync_upload.py'
BASE, GENERATIONS = Path(sys.argv[1]), sys.argv[2] == 'generations'
HUB = BASE / 'hub'
HUB.mkdir(parents=True)
os.environ.update(HF_HOME=str(BASE / 'hf'), HF_HUB_DISABLE_TELEMETRY='1', HF_LEROBOT_HOME=str(BASE / 'nobody'), FAKEHUB_TIMEOUT_S='0.2')
# LeRobot's loader names a lock after the cache's whole path, and Windows ends a path at 260 characters: a short one, as the
# station has it (``robot_env.READ_CACHE``). Else the upload's gate could check no dataset, and nothing was ever online.
os.environ.setdefault('HF_DATASETS_CACHE', str(BASE / 'c'))
os.environ.pop('HF_HUB_OFFLINE', None)
sys.path[:0] = [str(HERE.parent), str(REPO / 'native' / 'engine')]


def _harness():
    spec = importlib.util.spec_from_file_location('_who_sees_it_hub', str(HARNESS))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.write_fakehub(BASE / 'code')
    (HUB / 'tokens.json').write_text(json.dumps({module.LENA_TOKEN: {'name': 'lena', 'orgs': []}}), encoding='utf-8')
    os.environ['HF_TOKEN'] = module.LENA_TOKEN
    store = module.install_fakehub(BASE / 'code', HUB)
    from huggingface_hub import _commit_api, hf_api
    if hasattr(_commit_api, '_send_commit'):              # a newer client sends the commit from there
        _commit_api._send_commit = hf_api._send_commit
    return module, store


FK, STORE = _harness()
try:
    from edubotics_robot import bootstrap
    bootstrap.install()
except ImportError:                                       # the images' release: ROS is not needed for any of this
    class _Anything(types.ModuleType):
        __path__ = []

        def __getattr__(self, name):
            if name.startswith('__'):
                raise AttributeError(name)
            return type(name, (), {})
    for _name in ('rclpy', 'cv_bridge', 'sensor_msgs', 'sensor_msgs.msg', 'trajectory_msgs', 'trajectory_msgs.msg', 'nav_msgs',
                  'nav_msgs.msg', 'geometry_msgs', 'geometry_msgs.msg', 'physical_ai_interfaces', 'physical_ai_interfaces.msg',
                  'builtin_interfaces', 'builtin_interfaces.msg'):
        try:
            __import__(_name)
        except ImportError:
            sys.modules[_name] = _Anything(_name)

from huggingface_hub import HfApi  # noqa: E402
import lerobot.datasets.dataset_metadata as lerobot_metadata  # noqa: E402
import numpy as np  # noqa: E402
from physical_ai_server.daten import hub_reads, node_service  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import data_manager as M, dataset_paths as P, dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker, hf_token_store, hub_sync as HS  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

live = getattr(P, 'live_dir', Path)
if GENERATIONS:
    P.platform_compat.DATASET_GENERATIONS = True
API = HfApi(token=FK.LENA_TOKEN)
hf_token_store.hub_api = lambda *a, **k: HfApi(token=FK.LENA_TOKEN)
M.VISIBILITY_TIMEOUT_S = 0.25
JOINTS = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1']
PRIVATE, PUBLIC = 'Privat', 'Öffentlich'
OFFLINE = {'op': '*', 'kind': 'offline'}


def _method(path, name, namespace):
    """A method of the node, whose module needs ROS."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module([found], []), str(path), 'exec'), namespace)                                  # noqa: S102
    return namespace[name]


HAND_OVER = _method(Path(M.__file__).parents[1] / 'physical_ai_server.py', '_enqueue_dataset_upload', {
    'SYNC_UNCHECKED': M.SYNC_UNCHECKED, 'record_texts_de': M.record_texts_de})


def worker(request):
    """``hf_api_worker``'s own lines for an upload: ``(landed, the sentence, the code)``."""
    kwargs = {k: request[k] for k in ('repo_id', 'repo_type', 'local_dir')}
    kwargs['private'] = bool(request.get('private', True))
    kwargs |= {k: request[k] for k in ('expected_hub_sha', 'never_public', 'publish_private') if k in request}
    known = M.DataManager.upload_huggingface_repo.__code__.co_varnames
    landed = M.DataManager.upload_huggingface_repo(**{k: v for k, v in kwargs.items() if k in known})
    return landed, M.DataManager._last_hf_failure_reason_de or '', (M.DataManager._last_upload_extras or {}).get('code')


def faults(*what):
    path = HUB / 'faults.json'
    if what:
        path.write_text(json.dumps(what), encoding='utf-8')
    else:
        path.unlink(missing_ok=True)


@contextlib.contextmanager
def quiet():
    with open(os.devnull, 'w', encoding='utf-8') as nothing, contextlib.redirect_stdout(nothing), contextlib.redirect_stderr(nothing):
        yield


class World:
    """A student's robot and their account. Every take carries its number in every row, and ``how`` it was recorded."""
    number = 0

    def __init__(self, root):
        self.root, self.how, self.agreed, self.said = root / 'datasets', {}, set(), []
        (self.root / 'lena').mkdir(parents=True)
        faults()

    def path(self, name):
        return self.root / 'lena' / f'omx_f_{name}'

    @staticmethod
    def takes(folder):
        out = {}
        for file in sorted((Path(folder) / 'data').rglob('*.parquet')):
            for row in pq.read_table(file, columns=['episode_index', 'observation.state']).to_pylist():
                out.setdefault(row['episode_index'], int(round(row['observation.state'][0])))
        return [out[n] for n in sorted(out)]

    def here(self):
        return {n[6:]: self.takes(live(self.root / 'lena' / n)) for n in S.listed_names(self.root / 'lena')}

    def online(self):
        out = {}
        for repo in sorted((HUB / 'repos' / 'lena').glob('*')):
            refs, folder = STORE.load_refs(f'lena/{repo.name}'), BASE / 'look'
            shutil.rmtree(folder, ignore_errors=True)
            for path, entry in STORE.commit(f'lena/{repo.name}', refs['main'])['tree'].items():
                if path.startswith('data/'):
                    (folder / path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(STORE.blob_path(entry.get('lfs_sha256') or entry.get('sha256') or entry['sha']), folder / path)
            out[repo.name[6:]] = (refs['private'], self.takes(folder))
        return out

    # what the student does ─────────────────────────────────────────────────

    def lesson(self, name, choice, up=True, hub='on', dies=None):
        """One take with „Privat“ or „Öffentlich“, by the recorder. ``dies``: the process ends at that change on the disk."""
        before = {i for takes in self.here().values() for i in takes}
        World.number += 1
        number, request = World.number, []
        task = types.SimpleNamespace(
            task_name=name, task_type='record', user_id='lena', task_instruction=['Lege den Würfel in die Schale.'], fps=10, tags=[],
            warmup_time_s=0, episode_time_s=1, reset_time_s=0, num_episodes=1 if dies is None else 2, push_to_hub=up,
            private_mode=choice == PRIVATE, use_optimized_save_mode=True, record_rosbag2=False)

        def hand_over(repo_id, local_dir, private):
            log = types.SimpleNamespace(**{k: lambda *a, **q: None for k in ('info', 'warning', 'error')})
            HAND_OVER(types.SimpleNamespace(
                hf_api_worker=types.SimpleNamespace(is_alive=lambda: True, is_busy=lambda: False,
                                                    send_request=lambda r: request.append(r) or True),
                get_logger=lambda: log, data_manager=recorder, _publish_synthetic_upload_failed=print), repo_id, local_dir, private)

        def frames(n):
            return {c: np.full((48, 64, 3), (n * 7 + k * 90) % 250, dtype=np.uint8) for k, c in enumerate(('gripper', 'scene'))}
        lerobot_metadata.HF_LEROBOT_HOME = self.root
        recorder = M.DataManager(self.root, 'omx_f', task, upload_callback=hand_over)
        recorder._session_marker_enabled = True
        faults(*([OFFLINE] if hub == 'offline' else [{'op': '*_info', 'kind': 'delay', 'seconds': 0.6}] if hub == 'slow' else []))

        def session():
            if not recorder.check_lerobot_dataset(frames(0), JOINTS):
                return False
            n = 0
            while n < 100000:
                n += 1
                state = [float(number)] + [0.01 * (n % 100)] * (len(JOINTS) - 1)
                if recorder.record(images=frames(n), state=state, action=state) == recorder.RECORD_COMPLETED:
                    return True
            raise AssertionError('the lesson never ends')
        with quiet():
            started = session() if dies is None else self._dies_at(dies, session)
        faults()
        if dies is not None:
            return started
        for takes in self.here().values():
            for take in takes:
                if take not in before:
                    self.how.setdefault(take, choice)
        if not started:
            return 'refused: ' + recorder._last_warning_message
        return 'recorded' if not request else self._sent(request[0])

    def _dies_at(self, step, session):
        """The session in a child of its own that ends at its ``step``-th change below the datasets."""
        pid = os.fork()
        if pid == 0:
            left = [step]

            def change(event, args):
                if event in ('os.rename', 'os.remove', 'os.mkdir', 'os.rmdir', 'open') and str(self.root) in str(args[0]) and (
                        event != 'open' or isinstance(args[1], str) and set(args[1]) & set('wax+')):
                    left[0] -= 1
                    if left[0] < 0:
                        os._exit(7)
            sys.addaudithook(change)
            try:
                session()
            finally:
                os._exit(0)
        return 'dead' if os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 7 else 'finished'

    def _sent(self, request):
        with quiet():
            landed, why, code = worker(request)
        return 'uploaded' if landed else f'held back ({code}): {why}'

    def service(self):
        node = types.SimpleNamespace(data_manager=None, on_recording=False, robot_type='omx_f')
        service = node_service.DatenService(node, root=self.root, ros=False, start_threads=False, secret=b'x' * 32,
                                            spawn=lambda f, *a: f(*a), disk_free=lambda p: 10 ** 12, token_reader=lambda: '')
        service._sleep, service._account = (lambda s: None), (lambda: 'lena')
        service.run_edit_process = lambda payload, job_id=None: edit_worker.run_edit(payload, root=self.root)
        return service

    def start(self):
        with quiet():
            self.service().recover_all()
        return 'the robot starts'

    def asked(self, name):
        """What the upload dialog is told."""
        path, reads = self.path(name), hub_reads.HubReads.__new__(hub_reads.HubReads)
        reads.token, reads.api, reads.account = (lambda: ('t', 'f')), (lambda t: API), (lambda api, fp: 'lena')
        reads.view, reads.info_json = (lambda api, repo, sha, rec: HS.hub_view(api, repo)), (lambda *a: {})
        library = types.SimpleNamespace(
            path_of=lambda i: path, folder_of=live, record_of=S.own_record, meta_digest=S.meta_digest, decide=S.decide,
            local_for_hubstate=lambda i: {}, remember_if_current=lambda *a: None)
        return reads.hubstate(library, f'lena/omx_f_{name}')

    def daten(self, name, publish=False):
        """„Hochladen“ in Daten, with the dialog's own logic (``UploadCompareDialog.jsx``). ``publish``: the box that is never
        ticked by itself."""
        told = self.asked(name)
        hub, mine = told['hub'], told.get('private_here') or []
        request = {'mode': 'upload', 'repo_id': f'lena/omx_f_{name}', 'local_dir': str(self.path(name)), 'repo_type': 'dataset',
                   'author': '', 'private': bool(told['new_repo_private'])}
        request['expected_hub_sha'] = hub['head'] if hub and hub['exists'] else None
        warned = bool(mine and hub and hub['private'] is False)
        if publish:
            if not warned:
                return 'nobody asks'
            request['publish_private'] = told['meta_digest']
            self.agreed |= {self.takes(live(self.path(name)))[n] for n in mine}
        who = ('private' if (hub['private'] if hub else told['new_repo_private']) else 'public')
        return f'the dialog says {who}{", " + str([n + 1 for n in mine]) + " are private" if warned else ""}: {self._sent(request)}'

    def command(self, action, **args):
        service = self.service()
        with quiet():
            answer = service.command(action, json.dumps(args))
        if not answer['success']:
            return 'refused: ' + answer['message']
        job = next(j for j in service.state_payload()['jobs'] if j['job_id'] == answer['result']['job_id'])
        return 'done' if job['state'] == 'done' else f'{job["state"]}: {job.get("message")}'

    def _shown(self, name):
        return {'dataset': f'lena/omx_f_{name}', 'meta_digest': S.meta_digest(live(self.path(name)))}

    def split(self, name, new, takes):
        return self.command('edit', op='split', episodes=takes, new_name=new, owner_ns='lena', **self._shown(name))

    def delete(self, name, takes):
        return self.command('edit', op='delete', episodes=takes, **self._shown(name))

    def merge(self, one, two, new):
        shown = [{'id': f'lena/omx_f_{n}', 'meta_digest': S.meta_digest(live(self.path(n)))} for n in (one, two)]
        return self.command('edit', op='merge', datasets=shown, new_name=new, owner_ns='lena')

    def load(self, name, mode='new', to=None):
        target = self.path(to or name)
        shown = {'meta_digest': S.meta_digest(live(target))} if mode == 'replace' else {}
        with quiet():
            HS.download(API, f'lena/omx_f_{name}', None, target, mode=mode, robot_type='omx_f', **shown)
        return 'loaded'

    def both(self, name, publish=False):
        """„Beide behalten“, by the service's own job; its two downloads and its upload run here."""
        path, repo = self.path(name), f'lena/omx_f_{name}'
        head = STORE.load_refs(repo)['main']
        service, sent = self.service(), []

        class Loads:
            def __init__(self, service, request):
                self.request = request

            def run(self, cancel):
                r = HS.download(API, repo, self.request['revision'], path, mode=self.request['mode'], robot_type='omx_f')
                return {'ok': True, 'trees': r.get('trees'), 'private': r.get('private'), 'no_base': r.get('no_base')}

        def enqueue(key, request, release_after=None):
            sent.append(self._sent(request))
            service._release([release_after])
        service._enqueue_upload = enqueue
        service._await_upload = lambda waiter, cancel: {
            'status': 'Success' if sent[-1] == 'uploaded' else 'Failed', 'message': sent[-1], 'upload_code': 'private_here'}
        service._slot_fp = lambda: 'f'
        args = {'expected_hub_sha': head, **self._shown(name)}
        if publish:
            args['publish_private'] = args['meta_digest']
            self.agreed |= {self.takes(live(path))[n] for n in self.asked(name).get('private_here') or ()}
        real, node_service.DownloadProcess = node_service.DownloadProcess, Loads
        try:
            answer = service.command('keep_both', json.dumps(args))
            job = service.state_payload()['jobs'][-1] if answer['success'] else answer
        finally:
            node_service.DownloadProcess = real
        return ' / '.join([*sent, f'{job.get("state", "refused")}: {job.get("message") or ""}'])

    # what happens elsewhere ─────────────────────────────────────────────────

    def elsewhere(self, name, root):
        """Another robot of the class records „Öffentlich“ onto it."""
        other = World(root)
        other.how = self.how
        other.load(name)
        return other.lesson(name, PUBLIC)

    def website(self, name, private):
        refs = STORE.load_refs(f'lena/omx_f_{name}')
        refs['private'] = private
        STORE.save_refs(f'lena/omx_f_{name}', refs)
        if not private:
            self.agreed |= set(self.online()[name][1])
        return 'set on the website'

    def deleted_online(self, name):
        shutil.rmtree(HUB / 'repos' / 'lena' / f'omx_f_{name}')
        return 'deleted online'

    def empty_repository(self, name):
        API.create_repo(f'lena/omx_f_{name}', repo_type='dataset', private=False)
        return 'an empty public repository'

    def another_robot(self):
        shutil.rmtree(self.root)
        (self.root / 'lena').mkdir(parents=True)
        return 'another robot'

    # who sees it ────────────────────────────────────────────────────────────

    def leaked(self):
        """The takes recorded with „Privat“ that everybody can see and nobody published."""
        return sorted({i for private, takes in self.online().values() if not private for i in takes
                       if self.how.get(i) == PRIVATE and i not in self.agreed})

    def shown(self):
        def letters(takes):
            return ''.join('P' if self.how.get(i) == PRIVATE else 'o' for i in takes)
        return {'here': {n: letters(t) for n, t in self.here().items()},
                'online': {n: ('private ' if private else 'public ') + letters(t) for n, (private, t) in self.online().items()}}


WAYS = {
    # the checker's 21 ways (2026-12-25); 2.41.15 ended 17 of them with a private take in a public repository
    'private, uploaded': [('lesson', 'a', PRIVATE)],
    'public, uploaded': [('lesson', 'a', PUBLIC)],
    'private without upload, then public': [('lesson', 'a', PRIVATE, False), ('lesson', 'a', PUBLIC)],
    'private offline, then public': [('lesson', 'a', PRIVATE, True, 'offline'), ('lesson', 'a', PUBLIC)],
    'public online, then private': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE)],
    'public online, private while the question is slow': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, True, 'slow')],
    'the same, then public': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, True, 'slow'), ('lesson', 'a', PUBLIC)],
    'public online, private offline, then public': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, True, 'offline'), ('lesson', 'a', PUBLIC)],
    'public online, private without upload, then public': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('lesson', 'a', PUBLIC)],
    'public online, private without upload, Daten': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('daten', 'a')],
    'public online, private offline, Daten': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, True, 'offline'), ('daten', 'a')],
    'public online, private here, a newer one online, both': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('elsewhere', 'a'), ('both', 'a')],
    'public online, private here, deleted online, Daten': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('deleted_online', 'a'), ('daten', 'a')],
    'public offline, private offline, Daten': [
        ('lesson', 'a', PUBLIC, True, 'offline'), ('lesson', 'a', PRIVATE, True, 'offline'), ('daten', 'a')],
    'private, split, both parts in Daten': [
        ('lesson', 'a', PRIVATE, False), ('lesson', 'a', PRIVATE, False), ('split', 'a', 'neu', [0]), ('daten', 'neu'), ('daten', 'a')],
    'private and public, merged, Daten': [
        ('lesson', 'a', PUBLIC, False), ('lesson', 'b', PRIVATE, False), ('merge', 'a', 'b', 'm'), ('daten', 'm')],
    'private online, loaded elsewhere, copied, merged, deleted online, Daten': [
        ('lesson', 'a', PRIVATE), ('another_robot',), ('load', 'a'), ('load', 'a', 'copy', 'kopie'), ('lesson', 'b', PUBLIC, False),
        ('merge', 'a', 'b', 'm'), ('daten', 'kopie'), ('daten', 'm'), ('deleted_online', 'a'), ('daten', 'a')],
    'private online, made public on the website, one more private': [
        ('lesson', 'a', PRIVATE), ('website', 'a', False), ('lesson', 'a', PRIVATE)],
    'the same without upload, Daten': [
        ('lesson', 'a', PRIVATE), ('website', 'a', False), ('lesson', 'a', PRIVATE, False), ('daten', 'a')],
    'an empty public repository, private, then public': [
        ('empty_repository', 'a'), ('lesson', 'a', PRIVATE, False), ('lesson', 'a', PUBLIC)],
    'an empty public repository, private, Daten': [
        ('empty_repository', 'a'), ('lesson', 'a', PRIVATE, False), ('daten', 'a')],
    # the two ways out, and what must stay possible
    'out: into a dataset of their own': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('lesson', 'a', PUBLIC, False), ('daten', 'a'),
        ('split', 'a', 'neu', [1]), ('daten', 'a'), ('daten', 'neu')],
    'out: published on purpose, and the next one asks again': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('daten', 'a', True), ('lesson', 'a', PUBLIC),
        ('lesson', 'a', PRIVATE, False), ('daten', 'a')],
    'out: both, published on purpose': [
        ('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('elsewhere', 'a'), ('both', 'a', True)],
    'deleted again': [('lesson', 'a', PUBLIC), ('lesson', 'a', PRIVATE, False), ('delete', 'a', [1]), ('lesson', 'a', PUBLIC)],
    'private online, then public, deleted online, Daten': [
        ('lesson', 'a', PUBLIC, False), ('lesson', 'a', PRIVATE), ('deleted_online', 'a'), ('daten', 'a')],
    'made public on the website, one more public': [('lesson', 'a', PRIVATE), ('website', 'a', False), ('lesson', 'a', PUBLIC)],
    'a merge with a private part onto a public repository': [
        ('lesson', 'm', PUBLIC), ('another_robot',), ('lesson', 'a', PUBLIC, False), ('lesson', 'b', PRIVATE, False),
        ('merge', 'b', 'a', 'm'), ('daten', 'm')],
}
OFTEN = 6 if len(sys.argv) < 4 else int(sys.argv[3])      # every how many-th change the process of a private lesson dies at

if __name__ == '__main__':
    for number, (title, steps) in enumerate(WAYS.items()):
        for old in ('repos', 'blobs', 'cache'):
            shutil.rmtree(HUB / old, ignore_errors=True)
        assert not (HUB / 'repos').exists(), 'the last way is still online'
        world, said, error = World(BASE / f'w{number}'), [], None         # on Windows somebody may still have a file of the last one
        for step, *args in steps:
            try:
                said.append(getattr(world, step)(*args, *([BASE / f'o{number}'] if step == 'elsewhere' else [])))
            except Exception as e:  # noqa: BLE001 — said with all that came before it
                error = f'{step} {args}: {type(e).__name__}: {e}'
                break
        print(json.dumps({'way': title, 'said': said, 'error': error, 'leaked': world.leaked(), **world.shown()}), flush=True)
    if hasattr(os, 'fork') and OFTEN:
        world = World(BASE / 'world')
        world.lesson('a', PUBLIC, False)
        shutil.copytree(world.root, BASE / 'before')
        how, bare, step, tried = dict(world.how), [], 0, 0
        while True:
            for old in (world.root, *(HUB / x for x in ('repos', 'blobs', 'cache'))):
                shutil.rmtree(old, ignore_errors=True)
            shutil.copytree(BASE / 'before', world.root)
            world.how = dict(how)
            end = world.lesson('a', PRIVATE, False, 'on', step)
            world.start()
            if S.session_marker_path(world.path('a')).exists():
                world.command('repair', **world._shown('a'))
            for take in world.here()['a']:
                world.how.setdefault(take, PRIVATE)
            told, tried = world.asked('a'), tried + 1
            stands = [n for n, take in enumerate(world.here()['a']) if world.how[take] == PRIVATE]
            if told.get('private_here') != stands or told['new_repo_private'] is not bool(stands):
                bare.append([step, stands, told.get('private_here'), told['new_repo_private']])
            if end == 'finished':
                break
            step += OFTEN
        print(json.dumps({'way': 'a hard end at any moment', 'tried': tried, 'bare': bare}), flush=True)
