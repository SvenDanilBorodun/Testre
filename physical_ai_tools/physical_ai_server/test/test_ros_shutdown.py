#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The shutdown race of rclpy's executors (release 2.41.2's opi smoke test).

When rclpy's signal handler shuts the context down between ``spin()``'s
``context.ok()`` check and the next wait set, ``_rclpy.WaitSet`` raises
``RCLError: the given context is not valid`` out of ``spin()``; the smoke
test's SIGINT child then exited 1 after a correct finalize, and the node's
``main()`` ended the same way. ``ros_shutdown.ended_by_shutdown`` is the one
rule: ``ExternalShutdownException`` or ``RCLError`` AND the context no longer
ok. These tests pin the rule and reproduce the race in ``main()`` with a
scripted executor (``physical_ai_server.py`` imports rclpy and cannot be
imported here, so ``main`` is extracted by ``ast`` and exec'd on stubs, the
test_recording_shutdown idiom). The real-rclpy proof runs in the server image
(``.github/scripts/record_fsm_smoke.py``'s shutdown scenarios).
"""

from __future__ import annotations

import ast
import sys
import textwrap
import types
from pathlib import Path

import pytest

from physical_ai_server import ros_shutdown

_SERVER_PY = Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'physical_ai_server.py'
_SRC = _SERVER_PY.read_text(encoding='utf-8')
_MAIN = next(n for n in ast.parse(_SRC).body
             if isinstance(n, ast.FunctionDef) and n.name == 'main')


class FakeExternalShutdown(Exception):
    pass


class FakeRCLError(RuntimeError):
    pass


TYPES = (FakeExternalShutdown, FakeRCLError)


# ── the rule ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('error', [FakeRCLError('the given context is not valid'),
                                   FakeExternalShutdown()])
def test_either_type_with_the_context_down_is_the_shutdown(error):
    assert ros_shutdown.ended_by_shutdown(error, lambda: False, TYPES) is True


@pytest.mark.parametrize('error', [FakeRCLError('x'), FakeExternalShutdown()])
def test_either_type_while_the_context_is_ok_is_a_failure(error):
    assert ros_shutdown.ended_by_shutdown(error, lambda: True, TYPES) is False


@pytest.mark.parametrize('error', [RuntimeError('a callback broke'), ValueError(),
                                   KeyError('k'), OSError()])
def test_any_other_error_is_a_failure_even_with_the_context_down(error):
    assert ros_shutdown.ended_by_shutdown(error, lambda: False, TYPES) is False


def test_a_context_that_cannot_be_asked_proves_nothing():
    def broken():
        raise RuntimeError('no context')
    assert ros_shutdown.ended_by_shutdown(FakeRCLError(), broken, TYPES) is False


def test_without_rclpy_nothing_is_the_shutdown(monkeypatch):
    monkeypatch.setitem(sys.modules, 'rclpy', None)
    monkeypatch.setitem(sys.modules, 'rclpy.executors', None)
    assert ros_shutdown.shutdown_error_types() == ()
    assert ros_shutdown.ended_by_shutdown(FakeRCLError(), lambda: False) is False


def test_the_types_are_rclpys_own(monkeypatch):
    """ExternalShutdownException from rclpy.executors and RCLError from the
    implementation singleton rclpy's executors use themselves."""
    executors = types.ModuleType('rclpy.executors')
    executors.ExternalShutdownException = FakeExternalShutdown
    singleton = types.ModuleType('rclpy.impl.implementation_singleton')
    singleton.rclpy_implementation = types.SimpleNamespace(RCLError=FakeRCLError)
    for name, module in (('rclpy', types.ModuleType('rclpy')),
                         ('rclpy.executors', executors),
                         ('rclpy.impl', types.ModuleType('rclpy.impl')),
                         ('rclpy.impl.implementation_singleton', singleton)):
        monkeypatch.setitem(sys.modules, name, module)
    assert ros_shutdown.shutdown_error_types() == TYPES
    assert ros_shutdown.ended_by_shutdown(FakeRCLError(), lambda: False) is True


def test_the_module_imports_no_ros_at_load():
    tree = ast.parse(Path(ros_shutdown.__file__).read_text(encoding='utf-8'))
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert all(getattr(n, 'module', '') == '__future__' for n in top), \
        [ast.unparse(n) for n in top]


# ── main(): the race reproduced ─────────────────────────────────────────────

class _Context:
    def __init__(self):
        self.up = True


class _Executor:
    """spin() plays ``script``: the signal handler shuts the context down,
    then the wait set's construction raises (the race), or another error."""

    raise_after_shutdown = FakeRCLError('failed to initialize wait set: the given context is not valid')
    shut_context = True
    log = []

    def __init__(self, num_threads=None):
        pass

    def add_node(self, node):
        pass

    def spin(self):
        if type(self).shut_context:
            _CONTEXT.up = False
        raise type(self).raise_after_shutdown

    def shutdown(self):
        type(self).log.append('executor.shutdown')


class _Logger:
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)


class _Node:
    def __init__(self):
        self.logger = _Logger()
        self.studio_camera = types.SimpleNamespace(
            shutdown=lambda: _Executor.log.append('studio.shutdown'))

    def get_logger(self):
        return self.logger

    def __getattr__(self, name):
        if name.startswith('_'):
            return lambda: _Executor.log.append(name)
        raise AttributeError(name)

    def destroy_node(self):
        _Executor.log.append('destroy_node')


_CONTEXT = _Context()
_NODES = []


def _run_main(monkeypatch):
    monkeypatch.setattr(ros_shutdown, 'shutdown_error_types', lambda: TYPES)
    executors = types.ModuleType('rclpy.executors')
    executors.MultiThreadedExecutor = _Executor
    monkeypatch.setitem(sys.modules, 'rclpy.executors', executors)
    rclpy = types.SimpleNamespace(
        init=lambda args=None: None, ok=lambda: _CONTEXT.up,
        try_shutdown=lambda: _Executor.log.append('rclpy.try_shutdown'))
    signal_stub = types.SimpleNamespace(signal=lambda *a: None, SIGINT=2, SIG_DFL=0)

    def make_node():
        node = _Node()
        _NODES.append(node)
        return node
    ns = {'rclpy': rclpy, 'signal': signal_stub, 'gc': types.SimpleNamespace(freeze=lambda: None),
          'PhysicalAIServer': make_node, 'ros_shutdown': ros_shutdown}
    exec(compile(textwrap.dedent(ast.get_source_segment(_SRC, _MAIN)),  # noqa: S102
                 str(_SERVER_PY), 'exec'), ns)
    ns['main']()


@pytest.fixture(autouse=True)
def _reset():
    _CONTEXT.up = True
    _Executor.log = []
    _Executor.shut_context = True
    _Executor.raise_after_shutdown = FakeRCLError(
        'failed to initialize wait set: the given context is not valid')
    _NODES.clear()
    yield


def test_the_race_out_of_spin_ends_main_cleanly_after_the_whole_finally(monkeypatch):
    _run_main(monkeypatch)                      # no exception: exit code 0
    log = _Executor.log
    assert log[:2] == ['_shutdown_cloud_client', '_finalize_recording_on_shutdown'], log
    assert log[-3:] == ['executor.shutdown', 'destroy_node', 'rclpy.try_shutdown'], log
    assert _NODES[0].logger.lines == ['spin ended by the context shutdown (FakeRCLError)']


def test_an_external_shutdown_out_of_spin_ends_main_cleanly(monkeypatch):
    _Executor.raise_after_shutdown = FakeExternalShutdown()
    _run_main(monkeypatch)
    assert _Executor.log[-1] == 'rclpy.try_shutdown'


def test_the_same_error_while_the_context_is_ok_still_crashes_after_the_finally(monkeypatch):
    _Executor.shut_context = False
    with pytest.raises(FakeRCLError):
        _run_main(monkeypatch)
    assert _Executor.log[1] == '_finalize_recording_on_shutdown'
    assert _Executor.log[-1] == 'rclpy.try_shutdown'


def test_a_callback_error_during_the_stop_still_crashes(monkeypatch):
    _Executor.raise_after_shutdown = RuntimeError('a callback broke')
    with pytest.raises(RuntimeError, match='a callback broke'):
        _run_main(monkeypatch)
    assert _Executor.log[1] == '_finalize_recording_on_shutdown'


def test_the_smoke_child_uses_the_same_rule():
    smoke = (Path(__file__).resolve().parents[3] / '.github' / 'scripts'
             / 'record_fsm_smoke.py').read_text(encoding='utf-8')
    child = smoke[smoke.index('def shutdown_child('):smoke.index('os._exit(0)')]
    assert 'ros_shutdown.ended_by_shutdown(error, rclpy.ok)' in child
    assert child.index('except KeyboardInterrupt') < child.index('except Exception as error')
