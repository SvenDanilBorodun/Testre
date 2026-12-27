#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No callback in the group of ``/task/command`` can wait for a dataset's file (spec C, C5-05) or for the end of a process (C5-07).

The node's default callback group runs one callback at a time: ``/task/command`` (the FINISH and STOP of a
recording), the stop of a Cloud-Inferenz that moves the arm, the hand-over of a collision. A list of datasets waited
there 5 s for each pointer it could not read. And the node waited for the end of its Hugging Face helper, a second after
each upload: a model that ran meanwhile stood still, and its „Stoppen“ waited. The helper's own callbacks have another
group, and may not wait for it either: a worker less for as long is one nobody counted on (``thread_budget.py``).

A thread waits for a held file only inside ``platform_compat.patience``
(``test_platform_compat.py::test_nobody_waits_who_was_not_given_the_time``), and for a lock where the dataset code
sleeps by itself (``hub_sync.stage_lock``). Here every callback of the group is walked through the package's code: none
reaches either. The walk follows a name to every function it may mean, called or kept in a table of handlers (a method
to every class that has one, a module's function through the module's name in that file), so it finds too much rather
than too little. It does not see a function that reaches its call through a variable, a dict built on the spot or
another function's argument.
Which callbacks the group has is read off every registration without a group of its own;
``native/tests/test_no_command_waits.py`` boots the node and holds that list to the real group.
"""

from __future__ import annotations

import ast
import collections
import functools
from pathlib import Path
import re
import types

import pytest

PKG = Path(__file__).resolve().parents[1] / 'physical_ai_server'
NODE = ('physical_ai_server.py', 'safety/collision_monitor.py')         # one object: the node and its mixin
GIVES_TIME = ('patience', '_given_time', '_of_one_dataset')
DATASET_CODE = ('data_processing', 'daten')
# What the rest of the package calls the objects of a part: a method is followed into it only from these. Of the calibration
# they are asked for in ``test_the_calibration_s_objects_have_no_other_name``: ``start`` and ``write`` are also a thread's
# and a stream's.
DATASET_OBJECTS = re.compile(r'self|daten|dm|job|library|.*(data_manager|DataManager|hf_api_worker|worker|store|converter).*')
CALIBRATION = 'workflow/autocal/'
CALIBRATION_OBJECTS = re.compile(r'service|scene_calibration|_?store|Store\(.*\)')
NOT_OURS = ('np', 'math', 'cv2', 'process')                             # the last: an operating system's process

Function = collections.namedtuple('Function', 'file cls name nested calls gives_time')
HELPER_S = '_hf_status_timer_callback', 'control_hf_server_callback'   # the Hugging Face helper's, in a group of their own
ENDS = {'join', 'wait', 'communicate'}                                  # of a process: until it is over


def _objects_of(file):
    """What the others call the objects of the part ``file`` belongs to; None: of no such part."""
    return DATASET_OBJECTS if file.split('/')[0] in DATASET_CODE else CALIBRATION_OBJECTS if file.startswith(CALIBRATION) else None


def _name(func):
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None


def _calls(function):
    """``{(name, receiver)}`` of what the function itself calls, puts into a table, or fetches by name with
    ``getattr``; what it only hands on (a thread's target) runs elsewhere."""
    out, todo = set(), list(ast.iter_child_nodes(function))
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for kept in getattr(node, 'elts', None) or getattr(node, 'values', None) or ():
            if isinstance(kept, ast.Attribute):
                out.add((kept.attr, ast.unparse(kept.value).split('.')[-1]))
        if isinstance(node, ast.Call) and _name(node.func):
            receiver = ast.unparse(node.func.value).split('.')[-1] if isinstance(node.func, ast.Attribute) else ''
            out.add((_name(node.func), receiver))
            if _name(node.func) == 'getattr' and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                out.add((node.args[1].value, ast.unparse(node.args[0]).split('.')[-1]))
        todo += ast.iter_child_nodes(node)
    return out


def _modules(tree):
    """``{name: module}``: what a file calls the package's modules, and the functions it imports from them."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                out[alias.asname or alias.name.split('.')[-1]] = (
                    alias.name.split('.')[-1], (getattr(node, 'module', None) or '').split('.')[-1])
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and node.value.args \
                and 'sibling' in ast.unparse(node.value.func) + '_mod' and isinstance(node.value.args[-1], ast.Constant):
            out[_name(node.targets[0])] = (str(node.value.args[-1].value), '')
    return out


def _functions():
    found = collections.defaultdict(list)
    for path in PKG.rglob('*.py'):
        def walk(node, cls, inside):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    calls = _calls(child)
                    decorators = ' '.join(map(ast.unparse, child.decorator_list))
                    found[child.name].append(Function(
                        path.relative_to(PKG).as_posix(), cls, child.name, inside, calls,
                        any(name == 'patience' or name == 'sleep' and receiver == 'time' and child.name != 'retry_busy'
                            and path.relative_to(PKG).parts[0] in DATASET_CODE for name, receiver in calls)
                        or any(g in decorators for g in GIVES_TIME)))
                    walk(child, cls, True)
                else:
                    walk(child, child.name if isinstance(child, ast.ClassDef) else cls, inside)
        walk(ast.parse(path.read_text(encoding='utf-8')), None, False)
    return found


# How a callback is registered, and which argument it is.
REGISTERS = {'create_timer': 1, 'create_service': 2, 'create_subscription': 2, 'create_guard_condition': 0, 'set_timer': 2}


def _default_group():
    """Every callback the package registers without a group of its own."""
    out = set()
    for path in PKG.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'service_definitions':
                out |= {_name(entry.elts[2]) for entry in node.value.elts if len(entry.elts) == 3}
            if not isinstance(node, ast.Call):
                continue
            keywords = {k.arg: k.value for k in node.keywords}
            at = REGISTERS.get(_name(node.func))
            if at is not None and 'callback_group' not in keywords:
                given = [*node.args[at:at + 1], *(keywords[k] for k in ('callback', 'callback_function') if k in keywords)]
                out |= {_name(callback) for callback in given}
            if _name(keywords.get('timer_callback')):                   # Cloud-Inferenz's tick, by the timer manager
                out.add(_name(keywords['timer_callback']))
    return out - {'callback', None}                                     # the loop over service_definitions; a lambda


def _reached(start, functions, modules):
    """``{function: (caller, …)}`` of everything a call of ``start`` may run."""

    def follows(caller, name, receiver):
        same = [f for f in functions[name] if not f.nested or f.file == caller.file]
        for f in same:
            if receiver == 'self' and (f.cls != caller.cls and not {f.file, caller.file} <= set(NODE)):
                continue
            if receiver in NOT_OURS:
                continue
            if f.cls is None and f.file != caller.file and len({o.file for o in same}) > 1:
                there = Path(f.file).stem
                if there not in (modules[caller.file].get(receiver) or ()) + (modules[caller.file].get(name) or ()) \
                        and there not in receiver:
                    continue
            its = _objects_of(f.file)
            if f.cls and its is not None and its is not _objects_of(caller.file) and not its.fullmatch(receiver):
                continue
            yield f
    paths, todo = {}, collections.deque()
    for f in functions[start]:
        paths[f[:3]] = ()
        todo.append(f)
    while todo:
        f = todo.popleft()
        if f.gives_time and paths[f[:3]]:
            continue                                                    # it is found; who it calls is its own affair
        for name, receiver in f.calls:
            for g in follows(f, name, receiver):
                if g[:3] not in paths:
                    paths[g[:3]] = (*paths[f[:3]], f.name)
                    todo.append(g)
    return paths


@pytest.fixture(scope='module')
def package():
    functions = _functions()
    return types.SimpleNamespace(
        reached=functools.partial(_reached, functions=functions, modules={
            p.relative_to(PKG).as_posix(): _modules(ast.parse(p.read_text(encoding='utf-8'))) for p in PKG.rglob('*.py')}),
        given={f[:3] for fs in functions.values() for f in fs if f.gives_time},
        ends={f[:3] for fs in functions.values() for f in fs if any(name in ENDS and receiver == 'process' for name, receiver in f.calls)})


def test_the_group_is_the_one_of_task_command():
    group = _default_group()
    assert {'user_interaction_callback', 'cloud_inference_stop_callback', 'get_dataset_list_callback',
            '_on_resync_complete', '_cloud_inference_tick', '_stale_session_poll',
            'get_image_topic_list_callback'} <= group
    assert 20 <= len(group) <= 45


def test_no_callback_of_the_group_can_wait_for_a_file(package):
    for callback in sorted(_default_group()):
        paths = package.reached(callback)
        waits = {f'{file}::{name}': ' -> '.join((*paths[(file, cls, name)], name))
                 for file, cls, name in package.given & set(paths)}
        assert not waits, f'{callback} may wait for a file of a dataset, and nobody can stop the arm meanwhile: {waits}'


def test_no_callback_of_the_group_waits_for_a_process_to_end(package):
    for callback in sorted({*_default_group(), *HELPER_S}):
        paths = package.reached(callback)
        waits = {f'{file}::{name}': ' -> '.join((*paths[(file, cls, name)], name)) for file, cls, name in package.ends & set(paths)}
        assert not waits, f'{callback} may wait for a process to end, and nothing moves or stops the arm meanwhile: {waits}'


def test_the_walk_reaches_the_helper_and_would_see_a_process_waited_for(package):
    helper = 'data_processing/hf_api_worker.py', 'HfApiWorker', '_end_process'
    assert all(helper in package.reached(callback) for callback in HELPER_S)
    assert package.ends, 'somebody in the package waits for a process, and is seen'


def test_the_walk_would_see_one(package):
    """The record tick and Daten's command (groups of their own) have the time, and are found."""
    for callback, waits in (('_data_collection_timer_callback', ('data_processing/data_manager.py', 'DataManager',
                                                                 'check_lerobot_dataset')),
                            ('_command_callback', ('daten/node_service.py', 'DatenService', 'command'))):
        assert waits in package.given & set(package.reached(callback))
    # From the group itself it goes through the recorder and Daten into the dataset's files.
    paths = package.reached('_on_resync_complete')
    assert {('data_processing/data_manager.py', 'DataManager', '_checkpoint_dataset'),
            ('data_processing/lerobot_dataset_wrapper.py', 'LeRobotDatasetWrapper', 'reopen')} <= set(paths)
    assert ('daten/node_service.py', 'DatenService', '_enqueue_upload') in package.reached('control_hf_server_callback')
    paths = package.reached('get_dataset_list_callback')
    assert ('data_processing/dataset_paths.py', None, 'is_listed') in paths
    assert ('data_processing/dataset_paths.py', None, '_read_pointer') not in paths, 'a list asks the names alone'


def test_the_calibration_is_followed_from_whoever_has_it(package):
    """``/calibration/start`` is in the group: it reaches the skip and the store's writes, and gives them no time to wait."""
    paths = package.reached('calibration_start_callback')
    assert {('workflow/autocal/service.py', 'SceneCalibration', 'skip_arm_check'),
            ('workflow/autocal/store.py', 'Store', 'retire_arm_check'),
            ('utils/platform_compat.py', None, 'retry_busy')} <= set(paths)
    for reader in ('_load_workflow_calibration', '_read_arm_check'):
        assert ('workflow/autocal/store.py', 'Store', 'read') in package.reached(reader)


def _is_the_calibration(value):
    """A store or the service itself, made here or taken from the node; not what one of them answers."""
    if isinstance(value, ast.Call):
        return _name(value.func) in ('Store', 'SceneCalibration', '_build_scene_calibration') or _name(value.func) == 'getattr' \
            and isinstance(value.args[1], ast.Constant) and value.args[1].value == 'scene_calibration'
    return isinstance(value, ast.Attribute) and value.attr == 'scene_calibration'


def test_the_calibration_s_objects_have_no_other_name():
    """Else the walk would lose them: whoever outside it takes its service or one of its stores into a name takes one of these."""
    names = {}
    for path in PKG.rglob('*.py'):
        file = path.relative_to(PKG).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))) if not file.startswith(CALIBRATION) else ():
            if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr, ast.keyword)):
                continue
            values = [node.value.body, node.value.orelse] if isinstance(node.value, ast.IfExp) else [node.value]
            if any(map(_is_the_calibration, values)):
                name = node.arg if isinstance(node, ast.keyword) else _name(getattr(node, 'target', None) or node.targets[0])
                names[name] = file
    assert {'service', 'scene_calibration', 'store'} <= set(names)
    assert {name for name in names if not CALIBRATION_OBJECTS.fullmatch(name or '')} == set(), names


def _threads():
    """``{function: where}`` of what the package runs in a thread of its own: a thread's or a timer's target, a job of the
    service."""
    out = {}
    for path in PKG.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(node, ast.Call):
                continue
            target = {'Thread': [k.value for k in node.keywords if k.arg == 'target'], 'Timer': node.args[1:2],
                      '_spawn': node.args[:1]}.get(_name(node.func), ())
            out |= {_name(t): f'{path.name}:{node.lineno}' for t in target if _name(t)}
    return out


def test_every_thread_that_reads_a_dataset_has_the_time_to_wait(package):
    """``patience`` belongs to a thread. The jobs of the service were threads without any, so that a record held for 50 ms ended
    „Beide behalten“ behind its merge (2026-12-24)."""
    threads = _threads()
    assert {'_run_job', 'recover_all', '_ask', '_hint_loop', '_remember_loop'} <= set(threads), threads
    impatient = {}
    for name, where in sorted(threads.items()):
        paths = package.reached(name)
        tries = [f[:3] for f in paths if f[0] == 'utils/platform_compat.py' and f[2] == 'retry_busy']
        if tries and not {f for f in package.given if f[2] == name}:
            impatient[f'{name} ({where})'] = ' -> '.join((*paths[tries[0]], 'retry_busy'))
    assert impatient == {}


def test_everyone_who_gives_himself_time_is_known(package):
    """A new one is a decision: it runs in a process or a callback group of its own, or before the first frame."""
    assert {(file, name) for file, _, name in package.given} == {
        ('data_processing/edit_worker.py', 'main'), ('daten/download_worker.py', 'main'),       # worker processes
        ('data_processing/data_manager.py', '_upload_dataset_guarded'),                         # the HF worker process
        ('data_processing/data_manager.py', 'check_lerobot_dataset'),                           # the record tick, opening
        ('data_processing/data_manager.py', '_ask'),                                            # its hub thread
        ('data_processing/data_manager.py', '_check_dataset_exists'),                           # a Start behind an edit,
        ('data_processing/data_manager.py', '_run_sync_download'),                              # or its sync download
        ('data_processing/data_manager.py', 'wrapper'),                                         # _given_time itself
        ('data_processing/data_manager.py', 'end_for_shutdown'),                                # recording_shutdown's thread
        ('daten/node_service.py', 'command'),                                                   # /daten/command's group
        ('daten/node_service.py', '_recover'), ('daten/node_service.py', '_recover_held'),      # job and boot threads
        ('daten/node_service.py', '_run_job'), ('daten/node_service.py', 'recover_all'),        # every job of the service
        ('data_processing/hub_sync.py', 'stage_lock'),                                          # whoever holds a dataset
        ('data_processing/hub_sync.py', '_fetch'),                                              # the download worker process
        ('data_processing/hf_token_crypto.py', '_put_later'),                                   # a thread of its own
        ('workflow/autocal/service.py', '_solve'),                                              # the arm check's own
        ('workflow/autocal/service.py', '_handheld_solve'),                                     # the lens step's own
        *(('daten/library.py', name) for name in (                                              # the sidecar process
            'asked', 'path_of', 'folder_of', 'record_of', 'decide', 'meta_digest', 'summary', 'episode_data', 'clip',
            'thumb', 'local_for_hubstate', 'scan', '_entry_or_unreadable', '_hint_loop', 'remember_one')),
    }
