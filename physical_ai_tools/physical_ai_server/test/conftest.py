#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""pytest setup of the server suite: a safe destructor for pupil_apriltags' Detector (in tests only),
the native stack's platform-skip registry, and the proof's diagnostics.

The destructor:

pupil_apriltags (every release up to 1.0.4.post11, the newest) frees a Detector in the wrong
order: ``Detector.__del__`` destroys the tag families BEFORE ``apriltag_detector_destroy``, which
then reads the freed families (``apriltag_detector_clear_families`` -> ``quick_decode_uninit``).
That use-after-free crashes the interpreter at random (upstream issues #34, #46, #52; the fix PRs
#65 and #76 are not merged). CI's python-tests job hit it (exit 139, ``bindings.py`` line 398 in
``__del__``) once the real-detector tests ran there.

The node never frees its detector while it runs: it builds one Perception for its lifetime
(``physical_ai_server.py::_build_perception``), and the calibration service uses that one. The
tests, however, build and drop many. Here, and only here, a Detector is freed in the order the
AprilTag C examples use and the fix PRs propose: the detector first, then its families, each once.

The registry (spec C, C4-01), ``native/tests/platform_skips.json``, applies ONLY on the native stack:
both legs of ``.github/workflows/native-proof.yml`` set ``EDUBOTICS_NATIVE_STACK=1`` (exactly ``1``);
anywhere else (python-tests, the WSL images) the registry is not even read. What cannot pass on a
native platform yet is never skipped in its test file (acceptance 5) but is a registry entry — a
module, the platforms, its ``kind``, the reason and the package that closes it. Every kind but
``skip`` checks its own prediction, so a wrong one fails the run instead of hiding a test:

* ``raises``: the module cannot be imported there. It must fail to import with exactly that text
  and is then reported skipped; a module that imports after all is a collection error (the entry
  is stale and goes);
* ``xfail``: these ``tests`` of the module (a name, ``Class::name``, or the base name of a
  parametrised test) run and must FAIL there (strict): one that passes or skips fails the run;
* ``skips_itself``: these ``tests`` skip themselves there (their own ``skipif`` or ``pytest.skip``);
  the registry adds nothing and admits that skip, and one that runs and passes fails the run;
* ``skip``: these ``tests`` are not run there at all, ONLY because running them would cost the leg:
  ``skip_because`` is ``hangs`` or ``kills_the_worker`` (a test that ends its own process takes
  the pytest-xdist worker with it).

An entry of any other kind, or with a field its kind does not have, stops the run before any test.
On the native stack the run FAILS when a listed test its module no longer holds (it fails as a
test of its own), a ``raises`` module imports, or an entry's module is gone; when any other test
skips, unless it is ``pytest.importorskip`` of a module the registry's ``import_skips`` names (ROS,
which the native stack does not have); and when a ``must_run`` module the run was asked to cover ran
no test (none today; ``test_chunk_engine_parity.py`` until C5-00): a proof that skipped proves nothing. The
header names the detector's version.

On Windows a test that never ends is ended from outside after half an hour (``native/tests/tools/hang_guard.py``); on POSIX
the modules that wait import ``daten_timeout``'s fixture.

No test asks anybody outside this computer (``native/tests/tools/own_computer.py``).

The diagnostics (spec C, C4-01) are on only on the native stack AND where the leg names a directory in
``EDUBOTICS_PROOF_DIAGNOSTICS`` (the Windows leg does). Run 49104414649 printed its dots to [100%] and
never its summary; the runner stopped it at its bound, and the details of every failure went with it.
So the controller (or a run without workers) writes ``failures.txt`` there as the run goes: a line when
the session starts, every failure, error, unexpected pass and skip the registry refuses the moment its
report arrives (node id, outcome, the traceback's head and tail), and a line when every test has
finished, when the controller's test loop ends, when the session finishes and when pytest unconfigures,
each with its seconds since the start. And once a process's tests are done (a worker's test loop
ended; the controller's or a lone run's last test finished) it writes ``session-end-<process>.txt``:
its threads (a non-daemon one keeps the interpreter from exiting), its child processes, and from then
on every ``_HANG_DUMP_EVERY_S`` every thread's stack (``faulthandler``, which needs no GIL) until the
process ends. Every step is guarded: the diagnostics never change an outcome.
"""

from __future__ import annotations

import faulthandler
import importlib.util
import json
import os
import re
import struct
import sys
import threading
import time
from importlib import metadata
from pathlib import Path

import pytest


def _free_detector_first(self) -> None:
    """``Detector.__del__`` in the safe order; idempotent, never raises."""
    ptr = getattr(self, 'tag_detector_ptr', None)
    families = getattr(self, 'tag_families', None) or {}
    libc = getattr(self, 'libc', None)
    if ptr is None or libc is None:
        return
    self.tag_detector_ptr = None
    self.tag_families = {}
    try:
        libc.apriltag_detector_destroy.restype = None
        libc.apriltag_detector_destroy(ptr)
        for family, tf in families.items():
            destroy = getattr(libc, f'{family}_destroy')
            destroy.restype = None
            destroy(tf)
    except Exception:  # noqa: BLE001 — a destructor must not raise
        pass


def _install_safe_detector_destructor() -> None:
    try:
        import pupil_apriltags
    except Exception:  # noqa: BLE001 — absent or broken: nothing to patch (pupil_required decides)
        return
    pupil_apriltags.Detector.__del__ = _free_detector_first


_install_safe_detector_destructor()

# Windows has no socket.AF_UNIX: the code-RPC tests' sockets are the product's pipes there (spec C, C6-02).
if sys.platform == 'win32' and Path(__file__).with_name('conftest_code_transport.py').is_file():
    from conftest_code_transport import af_unix_over_pipes  # noqa: F401


# ---------------------------------------------------------------------------------------------
# The platform-skip registry (see the module docstring): only on the native stack.

SERVER_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = SERVER_ROOT.parents[1] / 'native' / 'tests' / 'platform_skips.json'
NATIVE_STACK_ENV = 'EDUBOTICS_NATIVE_STACK'
NATIVE = os.environ.get(NATIVE_STACK_ENV) == '1'
_TAG = 'platform_skips.json[{}]: '
_IMPORT_SKIP = re.compile(r"could not import '([^']+)'")   # pytest.importorskip's reason
# What an entry of each kind carries beyond module, platforms, kind, reason and closes_by.
_KIND_FIELDS = {'raises': {'raises'}, 'xfail': {'tests'}, 'skip': {'tests', 'skip_because'},
                'skips_itself': {'tests'}}
_SKIP_BECAUSE = ('hangs', 'kills_the_worker')


def _checked(entry: dict) -> dict:
    """The entry, or a UsageError when its kind is unknown or its fields are not its kind's."""
    module, kind = entry.get('module'), entry.get('kind')
    if kind not in _KIND_FIELDS:
        raise pytest.UsageError(f'platform_skips.json: {module}: unknown kind {kind!r}; '
                                f'the kinds are {", ".join(_KIND_FIELDS)}')
    fields = {'module', 'platforms', 'kind', 'reason', 'closes_by'} | _KIND_FIELDS[kind]
    if set(entry) != fields:
        raise pytest.UsageError(f'platform_skips.json: {module}: a {kind} entry holds exactly '
                                f'{", ".join(sorted(fields))}')
    if kind == 'skip' and entry['skip_because'] not in _SKIP_BECAUSE:
        raise pytest.UsageError(f'platform_skips.json: {module}: skip_because is '
                                f'{" or ".join(_SKIP_BECAUSE)}, not {entry["skip_because"]!r}')
    return entry


def _load_registry() -> dict:
    if not NATIVE:
        return {'entries': [], 'import_skips': {}, 'must_run': {}}
    if not REGISTRY.is_file():
        raise pytest.UsageError(f'{NATIVE_STACK_ENV}=1 but {REGISTRY} is missing')
    doc = json.loads(REGISTRY.read_text(encoding='utf-8'))
    doc['entries'] = [e for e in map(_checked, doc['entries']) if sys.platform in e['platforms']]
    return doc


_REGISTRY = _load_registry()
_ENTRIES = _REGISTRY['entries']
_MODULE_ENTRIES = {e['module']: e for e in _ENTRIES if 'raises' in e}
_TEST_ENTRIES = {f"{e['module']}::{t}": e for e in _ENTRIES for t in e.get('tests', ())}
_IMPORT_SKIPS = _REGISTRY['import_skips']
_MUST_RUN = _REGISTRY['must_run']
_unregistered: list = []
_mispredicted: list = []
_ran: dict = {}
_rootpath: list = []
_asked: list = []
_part: list = []                 # this run's one, when it is a part (--proof-part)


def pytest_addoption(parser):
    parser.addoption('--proof-part', metavar='NAME', help='run one part of this suite (native/tests/tools/proof_parts.py)')


def _native_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REGISTRY.with_name('tools') / f'{name}.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def pytest_configure(config):
    _rootpath.append(config.rootpath)
    _asked.extend(Path(config.invocation_params.dir, a.split('::', 1)[0]).resolve() for a in config.args)
    if (REGISTRY.with_name('tools') / 'own_computer.py').is_file():  # the server image's smoke test has these files alone
        config.pluginmanager.register(_native_tool('own_computer'))
    if NATIVE and sys.platform == 'win32':
        config.pluginmanager.register(_native_tool('hang_guard'))
    if part := config.getoption('--proof-part'):
        _part.append(_native_tool('proof_parts').Part(Path(__file__).resolve().parent, 'server', part))
        config.pluginmanager.register(_part[0])


def _reason(entry: dict) -> str:
    return _TAG.format(entry['module']) + f"{entry['reason']} (closes with {entry['closes_by']})"


def _rel(path) -> str:
    try:
        return Path(path).resolve().relative_to(SERVER_ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()


class _UnimportableHere(pytest.Module):
    """A registered module: must fail to import with the entry's text, and is then skipped."""

    registry_entry: dict = {}

    def collect(self):
        entry = self.registry_entry
        try:
            self.obj
        except self.CollectError as exc:
            if entry['raises'] in str(exc):
                pytest.skip(_reason(entry))
            raise
        raise self.CollectError(
            f"{entry['module']} imports on {sys.platform}: its platform_skips.json entry is stale "
            f"(it expected {entry['raises']!r}); remove it")


class _StaleEntry(pytest.Item):
    """A registered test that its file no longer holds (renamed or removed): fails the run."""

    def runtest(self):
        raise AssertionError(f"platform_skips.json names {self.registry_test} for {sys.platform}, "
                             'and its file holds no such test: rename or remove the entry')

    def reportinfo(self):
        return self.path, None, f'platform_skips.json entry {self.registry_test}'


@pytest.hookimpl(tryfirst=True)
def pytest_pycollect_makemodule(module_path, parent):
    entry = _MODULE_ENTRIES.get(_rel(module_path))
    if entry is None:
        return None
    module = _UnimportableHere.from_parent(parent, path=module_path)
    module.registry_entry = entry
    return module


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    # tryfirst: this sees the whole collection, before -k, -m or --deselect take anything away.
    seen, modules = set(), {}
    for item in items:
        file = _rel(item.path)
        modules.setdefault(file, item.getparent(pytest.Module))
        name = file + '::' + item.nodeid.split('::', 1)[1]
        for test in (name, name.split('[', 1)[0]):
            entry = _TEST_ENTRIES.get(test)
            if entry is not None:
                seen.add(test)
                if entry['kind'] == 'xfail':
                    item.add_marker(pytest.mark.xfail(reason=_reason(entry), strict=True))
                elif entry['kind'] == 'skip':
                    item.add_marker(pytest.mark.skip(reason=_reason(entry)))
                break
    for number, test in enumerate(sorted(_TEST_ENTRIES.keys() - seen)):
        module = modules.get(test.split('::', 1)[0])
        if module is not None:   # its file is in this run and holds no such test
            stale = _StaleEntry.from_parent(module, name=f'platform_skips_stale_entry_{number}')
            stale.registry_test = test
            items.append(stale)


def _skip_reason(report) -> str:
    longrepr = report.longrepr
    message = longrepr[2] if isinstance(longrepr, tuple) and len(longrepr) == 3 else str(longrepr)
    return message[len('Skipped: '):] if message.startswith('Skipped: ') else message


def _file_of(nodeid: str) -> str:
    root = Path(_rootpath[0]) if _rootpath else SERVER_ROOT
    return _rel(root / nodeid.split('::', 1)[0])


def _entry_of(nodeid: str):
    """The registry entry of this test (or of its module) for this platform, or None. A registered
    `skip` test may also skip by its own marker first (a `skipif` wins over the registry's `skip`)."""
    file = _file_of(nodeid)
    test = f"{file}::{nodeid.partition('::')[2]}"
    return (_MODULE_ENTRIES.get(file) or _TEST_ENTRIES.get(test)
            or _TEST_ENTRIES.get(test.split('[', 1)[0]))


def _judge(report):
    """The registry's verdict on one report: the problem it recorded, or None."""
    if not NATIVE:
        return None
    entry = _entry_of(report.nodeid)
    if getattr(report, 'when', None) == 'call' and report.outcome in ('passed', 'failed'):
        file = _file_of(report.nodeid)
        _ran[file] = _ran.get(file, 0) + 1
        if report.passed and entry is not None and entry['kind'] == 'skips_itself':
            _mispredicted.append(f'{report.nodeid}: registered to skip itself on {sys.platform}, and it '
                                 'passed: remove the entry')
            return _mispredicted[-1]
    if not report.skipped or hasattr(report, 'wasxfail'):
        return None
    reason = _skip_reason(report)
    if entry is not None and entry['kind'] == 'xfail':
        _mispredicted.append(f'{report.nodeid}: registered to fail on {sys.platform}, and it skipped: '
                             f'{reason}')
        return _mispredicted[-1]
    imported = _IMPORT_SKIP.match(reason)
    if entry is not None or (imported and imported[1].split('.')[0] in _IMPORT_SKIPS):
        return None
    _unregistered.append(f'{report.nodeid}: {reason}')
    return _unregistered[-1]


def pytest_collectreport(report):
    _note_report(report, _judge(report))


def pytest_runtest_logreport(report):
    _note_report(report, _judge(report))


def _asked_for(module: str) -> bool:
    path = (SERVER_ROOT / module).resolve()
    if any(not part.has(path.relative_to(Path(__file__).resolve().parent).as_posix()) for part in _part):
        return False             # another part runs it
    return any(path == asked or asked in path.parents for asked in _asked)


def _problems() -> list:
    if not NATIVE:
        return []
    found = [f"platform_skips.json names {e['module']} for {sys.platform}, and there is no such file"
             for e in _ENTRIES if not (SERVER_ROOT / e['module']).is_file()]
    found += [f'skipped without a platform_skips.json entry: {s}' for s in _unregistered]
    found += [f'platform_skips.json mispredicts {s}' for s in _mispredicted]
    found += [f'{module} must run on the native stack ({why}), and no test of it ran'
              for module, why in sorted(_MUST_RUN.items()) if _asked_for(module) and not _ran.get(module)]
    return found


def pytest_sessionfinish(session, exitstatus):
    # pytest-xdist's own hook (it stops the workers) and the JUnit writer's run before this one.
    done = 'pytest-xdist has stopped its workers, ' if _diag['role'] == 'controller' else ''
    _timeline(f'the session finished (exit status {int(exitstatus)}): {done}any JUnit file is written; '
              'the summary comes next')
    if hasattr(session.config, 'workerinput') or exitstatus not in (0, 1):
        return   # a worker judges nothing; an interrupted or broken run says why itself
    if _problems():
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    problems = _problems()
    if problems and not hasattr(config, 'workerinput'):
        terminalreporter.section('native/tests/platform_skips.json', red=True)
        for line in problems:
            terminalreporter.line(line)


def pytest_report_header(config):
    try:
        detector = metadata.version('pupil-apriltags')
    except metadata.PackageNotFoundError:
        detector = 'not installed'
    registry = (f'{len(_ENTRIES)} entries for {sys.platform}' if NATIVE
                else f'off ({NATIVE_STACK_ENV} is not 1)')
    return [f'pupil_apriltags: {detector}', f'platform_skips.json: {registry}']


# ---------------------------------------------------------------------------------------------
# The proof's diagnostics (see the module docstring): only on the native stack, and only where the
# leg names a directory. The controller of a pytest-xdist run, or a run without workers, writes
# failures.txt; every process writes its own session-end-<process>.txt.

DIAGNOSTICS_ENV = 'EDUBOTICS_PROOF_DIAGNOSTICS'
DIAGNOSTICS_DIR = os.environ.get(DIAGNOSTICS_ENV, '') if NATIVE else ''
FAILURES_FILE = 'failures.txt'
_HANG_DUMP_EVERY_S = 30.0
_TRACEBACK_HEAD, _TRACEBACK_TAIL = 12, 40
# faulthandler names a thread by its ident in hex, as wide as a C unsigned long (8 digits on Windows).
_IDENT_DIGITS = struct.calcsize('L') * 2
_diag: dict = {'role': None, 'start': None, 'session': None, 'timeline': None, 'finished': set(),
               'dump': None}


def _utc() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _elapsed() -> str:
    return '?' if _diag['start'] is None else f'{time.monotonic() - _diag["start"]:.1f} s'


def _diag_open(name: str):
    try:
        os.makedirs(DIAGNOSTICS_DIR, exist_ok=True)
        return open(os.path.join(DIAGNOSTICS_DIR, name), 'a', encoding='utf-8')
    except OSError as exc:
        sys.stderr.write(f'{DIAGNOSTICS_ENV}: cannot write {name} in {DIAGNOSTICS_DIR}: {exc}\n')
        return None


def _write(fh, text: str) -> bool:
    try:
        fh.write(text)
        fh.flush()
        return True
    except Exception:  # noqa: BLE001 — a diagnostic must not end the run
        return False


def _timeline(event: str) -> None:
    fh = _diag['timeline']
    if fh is not None and not _write(fh, f'== {_utc()} {event} [{_elapsed()}]\n'):
        _diag['timeline'] = None


def pytest_sessionstart(session):
    if not DIAGNOSTICS_DIR:
        return
    config = session.config
    worker = getattr(config, 'workerinput', None)
    if worker is not None:
        _diag['role'] = worker.get('workerid', 'worker')
    else:
        _diag['role'] = 'controller' if config.pluginmanager.has_plugin('dsession') else 'main'
    _diag['start'] = time.monotonic()
    _diag['session'] = session
    if worker is None:
        _diag['timeline'] = _diag_open(FAILURES_FILE)
        _timeline(f'the session started: pid {os.getpid()} ({_diag["role"]}), {" ".join(sys.argv)}')


def _trimmed(text: str) -> str:
    lines = text.splitlines()
    cut = len(lines) - _TRACEBACK_HEAD - _TRACEBACK_TAIL
    if cut > 0:
        lines = lines[:_TRACEBACK_HEAD] + [f'[... {cut} lines cut ...]'] + lines[-_TRACEBACK_TAIL:]
    return '\n'.join(lines)


def _failure_entry(report, problem):
    """What failures.txt says about one report, or None when it is no failure."""
    when = getattr(report, 'when', None)
    if report.failed:
        if when in (None, 'collect'):
            outcome = 'collection error'
        elif isinstance(report.longrepr, str) and report.longrepr.startswith('[XPASS(strict)]'):
            outcome = 'passed although expected to fail (strict xfail)'
        else:
            outcome = 'failed' if when == 'call' else f'error in {when}'
        if getattr(report, 'context', None) is not None:   # a subtest: pytest prints `u` for one under -q
            outcome = f'subtest {outcome}: {report.head_line}'
        detail = _trimmed(report.longreprtext)
    elif report.passed and when == 'call' and hasattr(report, 'wasxfail'):
        outcome, detail = 'passed although expected to fail', report.wasxfail
    elif problem is not None:
        outcome, detail = 'refused by platform_skips.json', problem
    else:
        return None
    where = getattr(getattr(getattr(report, 'node', None), 'gateway', None), 'id', None) or _diag['role']
    return f'== {_utc()} {outcome}: {report.nodeid} [{where}, {_elapsed()}]\n{detail}\n'


def _note_report(report, problem) -> None:
    fh = _diag['timeline']
    if fh is None:
        return
    try:
        entry = _failure_entry(report, problem)
    except Exception as exc:  # noqa: BLE001 — a diagnostic must not end the run
        entry = f'== {report.nodeid}: no description ({type(exc).__name__}: {exc})\n'
    if entry is not None and not _write(fh, entry):
        _diag['timeline'] = None


def _thread_lines() -> list:
    threads = threading.enumerate()
    lines = [f'threads ({len(threads)} that threading knows; a NON-DAEMON one keeps the interpreter from '
             'exiting):']
    for t in threads:
        kind = 'main' if t is threading.main_thread() else ('daemon' if t.daemon else 'NON-DAEMON')
        lines.append(f'  Thread 0x{t.ident or 0:0{_IDENT_DIGITS}x} {kind} {t.name!r}')
    return lines


def _child_lines() -> list:
    try:
        import psutil
    except ImportError:
        return ['child processes: not listed (psutil is not installed)']
    children = psutil.Process().children(recursive=True)
    lines = [f'child processes ({len(children)}, every generation):']
    for child in children:
        try:
            with child.oneshot():
                command = ' '.join(child.cmdline())[:300]
                lines.append(f'  pid {child.pid} parent {child.ppid()} {child.status()} {child.name()}: {command}')
        except psutil.Error as exc:
            lines.append(f'  pid {child.pid}: {type(exc).__name__}')
    return lines


def _arm_hang_dump(stage: str) -> None:
    """Once per process: the threads and the child processes now, then every thread's stack every
    _HANG_DUMP_EVERY_S until the process ends (repeat: a hang shows as the same stack again and again)."""
    if not DIAGNOSTICS_DIR or _diag['dump'] is not None:
        return
    role = _diag['role'] or 'main'
    fh = _diag_open(f'session-end-{role}.txt')
    if fh is None:
        return
    _diag['dump'] = fh   # faulthandler holds the file too; this keeps it open for Python's own writes
    lines = [f'== {_utc()} {stage} [{_elapsed()}]: pid {os.getpid()} ({role}), parent {os.getppid()}']
    for part in (_thread_lines, _child_lines):
        try:
            lines += part()
        except Exception as exc:  # noqa: BLE001 — a diagnostic must not end the run
            lines.append(f'{part.__name__}: {type(exc).__name__}: {exc}')
    lines.append(f"faulthandler: every thread's stack every {_HANG_DUMP_EVERY_S:g} s from now until this "
                 'process ends')
    if _write(fh, '\n'.join(lines) + '\n'):
        try:
            faulthandler.dump_traceback_later(_HANG_DUMP_EVERY_S, repeat=True, file=fh)
        except Exception as exc:  # noqa: BLE001 — a diagnostic must not end the run
            _write(fh, f'faulthandler: not armed ({type(exc).__name__}: {exc})\n')


def pytest_runtest_logfinish(nodeid, location):
    # The controller's own test loop is the wait for its workers, so it arms when the last test of the
    # run has finished, not when that loop ends.
    if _diag['timeline'] is None or _diag['dump'] is not None:
        return
    _diag['finished'].add(nodeid)
    collected = _diag['session'].testscollected
    if len(_diag['finished']) >= collected:
        _timeline(f'all {collected} tests finished; session-end-{_diag["role"]}.txt follows')
        _arm_hang_dump('every test finished')


@pytest.hookimpl(wrapper=True)
def pytest_runtestloop(session):
    try:
        return (yield)
    finally:
        if _diag['role'] == 'controller':   # pytest prints [100%] right after this
            _timeline('the test loop ended: every worker finished its session')
        _arm_hang_dump('the test loop ended')


def pytest_unconfigure(config):
    _timeline('pytest unconfigured; the interpreter exits next')
