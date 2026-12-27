# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``WorkflowManager.fail``: whatever carries the program's motions tells it that they are over
(the native app's arm bridge, D-20261225-an-interrupted-motion-is-over). The run ends as FAILED
with that sentence; a student's own „Stopp" stays one."""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from physical_ai_server.workflow.workflow_manager import WorkflowManager

REASON_DE = 'Der Roboterarm war kurz nicht erreichbar.'


def _wait(seconds, following=None):
    block = {'type': 'edubotics_wait_seconds', 'id': 'w', 'fields': {'SECONDS': seconds}}
    return {**block, 'next': {'block': following}} if following else block


SWEEP = {'fps': 25, 'points': [[0.004 * k, 0.6, 0.6, 0.0, 0.0, 0.9, 0.04 * k] for k in range(150)]}


def _program(*blocks) -> str:
    return json.dumps({'blocks': {'languageVersion': 0, 'blocks': list(blocks)},
                       'trajectories': {'sweep': SWEEP}})


REPLAY = {'type': 'edubotics_replay_trajectory', 'id': 'r', 'fields': {'NAME': 'sweep', 'SPEED': 1}}
WHEN = {'type': 'edubotics_when_broadcast', 'id': 'h', 'fields': {'NAME': 'nie'},
        'inputs': {'DO': {'block': _wait(0.1)}}}


class Run:
    def __init__(self, publisher=lambda points: None) -> None:
        self.said, self.finished, self.ended = [], [], []
        self.manager = WorkflowManager(
            publisher=publisher, emit_status=self.said.append, on_finished=self.finished.append,
            get_follower_joints=lambda: [0.0, 0.6, 0.6, 0.0, 0.0, 0.9],
            on_run_end=lambda *how: self.ended.append(how))

    def start(self, program: str, name: str = 'p') -> 'Run':
        self.said.clear(), self.finished.clear(), self.ended.clear()
        ok, message, _ = self.manager.start(program, name)
        assert ok, message
        return self

    def end(self) -> dict:
        deadline = time.monotonic() + 10.0
        while not self.ended:
            assert time.monotonic() < deadline, self.said[-3:]
            time.sleep(0.01)
        return [said for said in self.said if said.get('phase') in ('finished', 'stopped', 'error')]


@pytest.mark.parametrize('blocks', [(_wait(30),), (REPLAY, ), (WHEN,)], ids=['waits', 'moves', 'waits for an event'])
def test_a_program_that_is_failed_ends_as_failed_with_the_sentence(blocks):
    run = Run().start(_program(*blocks))
    time.sleep(0.3)
    begun = time.monotonic()
    run.manager.fail(REASON_DE)
    assert time.monotonic() - begun < 0.5, 'it waits for nobody'
    assert not run.manager.is_running
    said, = run.end()
    assert said['phase'] == 'error' and not said.get('error'), 'the page opens a box for an error that comes with the end'
    assert run.said[run.said.index(said) + 1:] == [{**said, 'phase': '', 'error': REASON_DE}], 'the red line at the program'
    assert REASON_DE not in [said.get('log_message') for said in run.said], 'or its Protokoll has it twice'
    assert run.finished == ['error'] and run.ended == [('p', 'error')]


def test_a_paused_program_ends_too():
    run = Run().start(_program(_wait(0.2, _wait(30))))
    run.manager.pause()
    time.sleep(0.4)
    run.manager.fail(REASON_DE)
    assert [said['phase'] for said in run.end()] == ['error']


def test_it_may_be_called_by_the_run_s_own_thread_and_nothing_is_published_after_it():
    """The bridge hears of a piece that did not arrive in the thread that published it."""
    pieces, threads = [], []

    def publisher(points):
        pieces.append(points)
        if len(pieces) == 2:
            threads.append(threading.current_thread().name)
            run.manager.fail(REASON_DE)
    run = Run(publisher)
    said, = run.start(_program(REPLAY)).end()
    assert said['phase'] == 'error' and run.said[-1]['error'] == REASON_DE
    assert len(pieces) == 2 and threads == ['workflow-p']


def test_a_code_program_s_student_process_is_ended_as_by_a_stop():
    asked = []
    run = Run().start(_program(_wait(30)))
    run.manager._program = SimpleNamespace(request_stop=lambda: asked.append(1))
    run.manager.fail(REASON_DE)
    assert run.end()[0]['phase'] == 'error' and asked == [1]


def test_a_student_s_own_stop_stays_one_whatever_comes_after_it():
    run = Run().start(_program(_wait(30)))
    stops = threading.Thread(target=run.manager.stop)
    stops.start()
    while run.manager.is_running:
        time.sleep(0.001)
    run.manager.fail(REASON_DE)
    stops.join(10)
    said, = run.end()
    assert said['phase'] == 'stopped' and 'error' not in said and run.finished == ['stopped']


def test_the_run_after_a_failed_one_knows_nothing_of_it():
    run = Run().start(_program(_wait(30)))
    run.manager.fail(REASON_DE)
    run.end()
    run.manager.fail(REASON_DE)                  # nothing runs: nothing happens, and nothing is kept for the next
    assert [said['phase'] for said in run.start(_program(_wait(0.1)), 'q').end()] == ['finished']
    run.start(_program(_wait(30)), 'r')
    run.manager.stop()
    assert [said['phase'] for said in run.end()] == ['stopped']
