#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A task for the Hugging Face worker is worked on or refused, never lost.

The node stops a worker that was idle for five looks (2.5 s). An upload asked for in that moment used to go to a worker
that was ending: the student read „wird hochgeladen“ and then nothing (6 of 6 in the whole robot tier). So the node lets
go of the worker before it stops it, and a worker takes a task and retires under one lock. And nobody waits for the
process: a second in which the node waited was one in which the arm of a running model stood still.

The node's own methods (read from its source: the module needs ROS) and the real ``HfApiWorker``; its process is a
thread that works the real queue. It is slow to die, and whoever waits for it is written down.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
from pathlib import Path
import queue
import random
import sys
import textwrap
import threading
import time
import types

import pytest

from physical_ai_server.data_processing import record_texts_de

PACKAGE = Path(__file__).resolve().parents[1] / 'physical_ai_server'
METHODS = ('_init_hf_api_worker', '_tell_hf_status', '_hf_status_timer_callback', '_enqueue_dataset_upload', '_take_hf_api_worker',
           '_cleanup_hf_api_worker', '_stop_hf_api_worker', '_cancel_hf_api_worker')
WAIT_S = 30.0


class _Process:
    """The child: takes what is in the queue, in its order, until it is killed. Then it is alive for as long as ``may_end`` holds it."""

    waited_for = 0

    def __init__(self, target=None, args=()):
        self.pid = 1
        self.may_end = threading.Event()
        self.may_end.set()
        self.may_work = threading.Event()
        self.may_work.set()
        self.done = []
        self._killed = False
        self._thread = threading.Thread(target=self._run, args=args, daemon=True)

    def _run(self, tasks, results, progress):
        while True:
            task = tasks.get()
            self.may_work.wait(WAIT_S)
            if self._killed:
                return
            self.done.append(task['repo_id'])
            progress.put({'type': 'upload_extras', 'extras': {}})
            results.put(('success', task['repo_id']))

    def start(self):
        self._thread.start()

    def is_alive(self):
        return self._thread.is_alive() and not (self._killed and self.may_end.is_set())

    def join(self, timeout=None):
        _Process.waited_for += 1
        end = time.monotonic() + (WAIT_S if timeout is None else timeout)
        while self.is_alive() and time.monotonic() < end:
            time.sleep(0.01)

    def kill(self):
        self._killed = True
        self.may_work.set()


@pytest.fixture
def module(monkeypatch):
    stub = types.ModuleType('physical_ai_server.data_processing.data_manager')
    stub.DataManager = type('DataManager', (), {})
    monkeypatch.setitem(sys.modules, stub.__name__, stub)
    spec = importlib.util.spec_from_file_location('_hf_api_worker_loses_no_task',
                                                  PACKAGE / 'data_processing' / 'hf_api_worker.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    processes = []
    monkeypatch.setattr(_Process, 'waited_for', 0)

    def process(**kwargs):
        processes.append(_Process(**kwargs))
        return processes[-1]
    monkeypatch.setattr(module, '_MP_CTX', types.SimpleNamespace(Queue=queue.Queue, Process=process))
    from physical_ai_server.utils import platform_compat
    monkeypatch.setattr(platform_compat, 'end_with_this_process', lambda process: None)
    module.processes = processes
    return module


class _Timers:
    running = 0

    def __init__(self, node):
        self._on = False

    def set_timer(self, **_kwargs):
        pass

    def start(self, timer_name):
        self._on = True
        _Timers.running += 1

    def stop(self, timer_name):
        _Timers.running -= self._on
        self._on = False


@pytest.fixture
def node(module, monkeypatch):
    monkeypatch.setattr(_Timers, 'running', 0)
    names = {'HfApiWorker': module.HfApiWorker, 'TimerManager': _Timers, 'threading': threading,
             'record_texts_de': record_texts_de, 'SYNC_UNCHECKED': object(),
             'time': types.SimpleNamespace(sleep=lambda _s: None)}
    found = {}
    for item in ast.walk(ast.parse((PACKAGE / 'physical_ai_server.py').read_text(encoding='utf-8'))):
        if isinstance(item, ast.FunctionDef) and item.name in METHODS:
            exec(compile(textwrap.dedent(ast.unparse(item)), item.name, 'exec'), names)  # noqa: S102
            found[item.name] = names[item.name]
    assert set(found) == set(METHODS)
    node = type('Node', (), found)()
    node.said = []
    node.hf_status_publisher = object()
    node._hf_worker_lock = threading.Lock()
    node._hf_worker_cb_group = object()
    node.hf_api_worker = node.hf_status_timer = None
    node.get_logger = lambda: types.SimpleNamespace(info=lambda _m: None, warning=lambda _m: None,
                                                    error=node.said.append)
    node.statuses = []
    node._publish_hf_operation_status_msg = node.statuses.append
    node._publish_synthetic_upload_failed = lambda repo, _message: node.statuses.append(
        {'status': 'Failed', 'repo_id': repo})
    node._init_hf_api_worker()
    return node


def _until(condition):
    end = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.001)


def _ended(node, repo):
    """Looks as the timer does until the student has read how ``repo`` ended."""
    def ends():
        return [s['status'] for s in node.statuses if s['repo_id'] == repo and s['status'] in ('Success', 'Failed')]
    _until(lambda: node._hf_status_timer_callback() or ends())
    return ends()


def _idle_end(node):
    """The fifth idle look."""
    for _ in range(4):
        node._hf_status_timer_callback()
    assert node.hf_api_worker is not None
    node._hf_status_timer_callback()


def test_an_upload_asked_for_while_the_idle_worker_ends_is_worked_on(module, node):
    first = module.processes[0]
    first.may_end.clear()
    _idle_end(node)
    assert first.is_alive()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    assert _ended(node, 'lena/a') == ['Success']
    assert [p.done for p in module.processes] == [[], ['lena/a']] and _Timers.running == 1 and node.said == []


@pytest.mark.parametrize('ends', ['idle', 'cancelled', 'stalled'])
def test_nobody_waits_for_a_worker_that_does_not_die(module, node, monkeypatch, ends):
    first, begun = module.processes[0], time.monotonic()
    first.may_end.clear()
    if ends == 'idle':
        _idle_end(node)
    elif ends == 'cancelled':
        first.may_work.clear()
        node._enqueue_dataset_upload('lena/a', '/data/a')
        node._cancel_hf_api_worker()
        assert node.statuses[-1]['status'] == 'Idle' and node.statuses[-1]['operation'] == 'stop'
    else:
        first.may_work.clear()
        node._enqueue_dataset_upload('lena/a', '/data/a')
        monkeypatch.setattr(node.hf_api_worker.stall_watch, 'stalled', lambda now: True)
        node._hf_status_timer_callback()
        assert node.statuses[-1]['status'] == 'Failed'
    assert first._killed and first.is_alive() and _Process.waited_for == 0 and time.monotonic() - begun < 0.5


def test_the_node_s_own_end_leaves_no_process_behind(module, node):
    """Nobody else is kept waiting there, and one that is still dying would outlive the robot's process for a moment."""
    node._cleanup_hf_api_worker()
    assert module.processes[0]._killed and _Process.waited_for == 1
    node._cleanup_hf_api_worker()                         # and there may be none
    assert _Process.waited_for == 1


def test_a_helper_that_does_not_end_keeps_the_node_s_own_end_for_a_moment_only(module, node):
    """What the node still has to put away comes after it, and the launch gives the node only so long for its end."""
    module.processes[0].may_end.clear()
    begun = time.monotonic()
    node._cleanup_hf_api_worker()
    assert module.processes[0].is_alive() and time.monotonic() - begun < WAIT_S / 5


def test_what_an_upload_says_of_itself_is_waited_for_until_the_next_look(module, node):
    """It comes on another queue than the result, which can overtake it. No look waits for it."""
    worker = node.hf_api_worker
    module.processes[0].may_work.clear()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    worker.output_queue.put(('success', 'lena/a'))
    begun = time.monotonic()
    first = worker.check_task_status()
    assert first['status'] == 'Uploading' and worker.is_busy() and time.monotonic() - begun < 0.2
    worker.progress_queue.put({'type': 'upload_extras', 'extras': {'repo_type': 'dataset', 'info_json': '{}'}})
    second = worker.check_task_status()
    assert (second['status'], second['repo_type'], second['info_json']) == ('Success', 'dataset', '{}') and not worker.is_busy()


def test_an_upload_that_says_nothing_of_itself_ends_all_the_same(module, node, monkeypatch):
    worker = node.hf_api_worker
    module.processes[0].may_work.clear()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    worker.output_queue.put(('success', 'lena/a'))
    assert worker.check_task_status()['status'] == 'Uploading'
    module.processes[0].kill()                            # it died with its result told
    monkeypatch.setattr(module, 'UPLOAD_EXTRAS_WAIT_S', 0.0)
    assert worker.check_task_status()['status'] == 'Success' and worker.check_task_status()['status'] == 'Idle'


def test_a_task_that_comes_before_the_worker_retires_keeps_it(module, node):
    for _ in range(4):
        node._hf_status_timer_callback()
    worker, look = node.hf_api_worker, node.hf_api_worker.check_task_status

    def look_and_then(asked=[]):  # noqa: B006
        status = look()
        if not asked:
            asked.append(node._enqueue_dataset_upload('lena/a', '/data/a'))
        return status
    worker.check_task_status = look_and_then
    node._hf_status_timer_callback()
    assert node.hf_api_worker is worker and _ended(node, 'lena/a') == ['Success']
    assert [p.done for p in module.processes] == [['lena/a']]


def test_a_worker_that_works_or_is_retired_refuses(module, node):
    worker = node.hf_api_worker
    assert worker.send_request({'mode': 'upload', 'repo_id': 'lena/a'})
    assert not worker.send_request({'mode': 'upload', 'repo_id': 'lena/b'}) and not worker.retire()
    _until(lambda: worker.check_task_status()['status'] == 'Success')
    assert worker.retire() and worker.is_alive() and not worker.send_request({'mode': 'upload', 'repo_id': 'lena/c'})
    assert module.processes[0].done == ['lena/a']


def test_an_upload_right_after_a_cancel_keeps_its_worker(module, node):
    first = module.processes[0]
    first.may_end.clear()
    node._cancel_hf_api_worker()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    second = node.hf_api_worker
    first.may_end.set()
    assert node.hf_api_worker is second and _Timers.running == 1 and _ended(node, 'lena/a') == ['Success']


def test_who_still_holds_a_cancelled_worker_is_refused(module, node, monkeypatch):
    """Between the moment it is taken out of the node and its end."""
    worker = node.hf_api_worker
    monkeypatch.setattr(node, '_stop_hf_api_worker', lambda timer, worker: None)
    node._cancel_hf_api_worker()
    assert worker.is_alive() and not worker.send_request({'mode': 'upload', 'repo_id': 'lena/a'})


def test_a_dead_workers_idle_end_leaves_its_successor_alone(module, node):
    """The fifth look has read „idle“ from a worker that died; the new one uploads by now."""
    for _ in range(4):
        node._hf_status_timer_callback()
    old, look = node.hf_api_worker, node.hf_api_worker.check_task_status

    def look_and_then():
        status = look()
        module.processes[0].kill()
        node._enqueue_dataset_upload('lena/a', '/data/a')
        node._hf_idle_count = 4                           # what this look had counted before the new start
        return status
    old.check_task_status = look_and_then
    node._hf_status_timer_callback()
    assert node.hf_api_worker not in (None, old) and _Timers.running == 1
    assert _ended(node, 'lena/a') == ['Success']


def test_a_task_its_worker_died_with_is_told_before_the_next(module, node):
    told = []
    node.daten = types.SimpleNamespace(on_hf_status=told.append)
    module.processes[0].may_work.clear()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    module.processes[0].kill()
    node._enqueue_dataset_upload('lena/b', '/data/b')
    assert _ended(node, 'lena/b') == ['Success']
    ends = [(s['repo_id'], s['status']) for s in node.statuses if s['status'] in ('Success', 'Failed')]
    assert ends == [('lena/a', 'Failed'), ('lena/b', 'Success')]
    assert [s for s in told if s['status'] in ('Success', 'Failed')] == \
        [s for s in node.statuses if s['status'] in ('Success', 'Failed')]


def test_two_who_look_at_once_tell_an_end_once(module, node, monkeypatch):
    """The timer, and whoever starts the dead worker's successor."""
    module.processes[0].may_work.clear()
    node._enqueue_dataset_upload('lena/a', '/data/a')
    both = threading.Barrier(2)

    def is_alive():                                       # neither goes on before the other looks too, or cannot
        with contextlib.suppress(threading.BrokenBarrierError):
            both.wait(0.2)
        return False
    monkeypatch.setattr(module.processes[0], 'is_alive', is_alive)
    told = []
    looks = [threading.Thread(target=lambda: told.append(node.hf_api_worker.check_task_status()['status']), daemon=True)
             for _ in range(2)]
    [t.start() for t in looks]
    [t.join(WAIT_S) for t in looks]
    module.processes[0].kill()
    assert sorted(told) == ['Failed', 'Idle']


def test_a_task_taken_the_moment_the_last_one_ends_is_not_forgotten(module, node):
    worker, asked = node.hf_api_worker, []

    class Watched(type(worker)):
        @property
        def is_processing(self):
            return self.__dict__['busy']

        @is_processing.setter
        def is_processing(self, value):
            ends = self.__dict__.get('busy') and not value and not asked
            self.__dict__['busy'] = value
            if ends:
                asked.append(self.send_request({'mode': 'upload', 'repo_id': 'lena/b', 'local_dir': '/data/b'}))
    worker.__dict__['busy'] = worker.__dict__.pop('is_processing')
    worker.__class__ = Watched
    node._enqueue_dataset_upload('lena/a', '/data/a')
    assert _ended(node, 'lena/a') == ['Success'] and asked == [True]
    assert worker.current_task['repo_id'] == 'lena/b' and _ended(node, 'lena/b') == ['Success']


def test_no_timer_runs_on_after_the_idle_end(module, node):
    _idle_end(node)
    assert (node.hf_api_worker, node.hf_status_timer, _Timers.running) == (None, None, 0)


def test_two_who_need_a_worker_start_one(module, node):
    node._cleanup_hf_api_worker()
    gate = threading.Barrier(2)

    def need():
        gate.wait(WAIT_S)
        node._init_hf_api_worker()
    both = [threading.Thread(target=need, daemon=True) for _ in range(2)]
    [t.start() for t in both]
    [t.join(WAIT_S) for t in both]
    assert len(module.processes) == 2 and _Timers.running == 1


def test_a_dead_workers_timer_goes_with_it(module, node):
    module.processes[0].kill()
    node._init_hf_api_worker()
    assert len(module.processes) == 2 and _Timers.running == 1


def test_whatever_the_moment_no_accepted_task_is_lost(module, node):
    """Uploads at random moments beside the timer's looks: each ends, with „Success“ when it was accepted."""
    over = threading.Event()

    def looks():
        while not over.is_set():
            node._hf_status_timer_callback()
            time.sleep(0.0002)
    timer = threading.Thread(target=looks, daemon=True)
    timer.start()
    try:
        chance = random.Random(5)
        for n in range(300):
            node._enqueue_dataset_upload(f'lena/{n}', '/data/a')
            _until(lambda: any(s['repo_id'] == f'lena/{n}' and s['status'] in ('Success', 'Failed')
                               for s in node.statuses[-50:]))
            time.sleep(chance.uniform(0, 0.005))
    finally:
        over.set()
        timer.join(WAIT_S)
    good = [s['repo_id'] for s in node.statuses if s['status'] == 'Success']
    assert good == [repo for p in module.processes for repo in p.done] and len(good) >= 290
    assert len(module.processes) > 3                      # the idle end was met
