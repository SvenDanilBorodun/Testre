#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""pytest setup of the server suite: a safe destructor for pupil_apriltags' Detector (in tests only),
and the native stack's platform-skip registry.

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
module, the platforms, the reason and the package that closes it — of one of two kinds:

* ``raises``: the module cannot be imported there. It must fail to import with exactly that text
  and is then reported skipped; a module that imports after all is a collection error (the entry
  is stale and goes);
* ``tests``: these tests of the module (a name, ``Class::name``, or the base name of a
  parametrised test) are skipped there with the entry's reason.

On the native stack the run FAILS when a listed test its module no longer holds (it fails as a
test of its own), a ``raises`` module imports, or an entry's module is gone; when any other test
skips, unless it is ``pytest.importorskip`` of a module the registry's ``import_skips`` names (ROS,
which the native stack does not have); and when a ``must_run`` module the run was asked to cover ran
no test (``test_chunk_engine_parity.py``, acceptance 3): a proof that skipped proves nothing. The
header names the detector's version.
"""

from __future__ import annotations

import json
import os
import re
import sys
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


# ---------------------------------------------------------------------------------------------
# The platform-skip registry (see the module docstring): only on the native stack.

SERVER_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = SERVER_ROOT.parents[1] / 'native' / 'tests' / 'platform_skips.json'
NATIVE_STACK_ENV = 'EDUBOTICS_NATIVE_STACK'
NATIVE = os.environ.get(NATIVE_STACK_ENV) == '1'
_TAG = 'platform_skips.json[{}]: '
_IMPORT_SKIP = re.compile(r"could not import '([^']+)'")   # pytest.importorskip's reason


def _load_registry() -> dict:
    if not NATIVE:
        return {'entries': [], 'import_skips': {}, 'must_run': {}}
    if not REGISTRY.is_file():
        raise pytest.UsageError(f'{NATIVE_STACK_ENV}=1 but {REGISTRY} is missing')
    doc = json.loads(REGISTRY.read_text(encoding='utf-8'))
    doc['entries'] = [e for e in doc['entries'] if sys.platform in e['platforms']]
    return doc


_REGISTRY = _load_registry()
_ENTRIES = _REGISTRY['entries']
_MODULE_ENTRIES = {e['module']: e for e in _ENTRIES if 'raises' in e}
_TEST_ENTRIES = {f"{e['module']}::{t}": e for e in _ENTRIES for t in e.get('tests', ())}
_IMPORT_SKIPS = _REGISTRY['import_skips']
_MUST_RUN = _REGISTRY['must_run']
_unregistered: list = []
_ran: dict = {}
_rootpath: list = []
_asked: list = []


def pytest_configure(config):
    _rootpath.append(config.rootpath)
    _asked.extend(Path(config.invocation_params.dir, a.split('::', 1)[0]).resolve() for a in config.args)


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
            if test in _TEST_ENTRIES:
                seen.add(test)
                item.add_marker(pytest.mark.skip(reason=_reason(_TEST_ENTRIES[test])))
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


def _registered(nodeid: str) -> bool:
    """Is this test (or its module) a registry entry for this platform? A registered test may also
    skip by its own marker first (a `skipif` wins over the registry's `skip`)."""
    file, _, name = nodeid.partition('::')
    file = _file_of(nodeid)
    test = f'{file}::{name}'
    return file in _MODULE_ENTRIES or test in _TEST_ENTRIES or test.split('[', 1)[0] in _TEST_ENTRIES


def _judge(report) -> None:
    if not NATIVE:
        return
    if getattr(report, 'when', None) == 'call' and report.outcome in ('passed', 'failed'):
        file = _file_of(report.nodeid)
        _ran[file] = _ran.get(file, 0) + 1
    if not report.skipped or hasattr(report, 'wasxfail'):
        return
    reason = _skip_reason(report)
    imported = _IMPORT_SKIP.match(reason)
    if _registered(report.nodeid) or (imported and imported[1].split('.')[0] in _IMPORT_SKIPS):
        return
    _unregistered.append(f'{report.nodeid}: {reason}')


def pytest_collectreport(report):
    _judge(report)


def pytest_runtest_logreport(report):
    _judge(report)


def _asked_for(module: str) -> bool:
    path = (SERVER_ROOT / module).resolve()
    return any(path == asked or asked in path.parents for asked in _asked)


def _problems() -> list:
    if not NATIVE:
        return []
    found = [f"platform_skips.json names {e['module']} for {sys.platform}, and there is no such file"
             for e in _ENTRIES if not (SERVER_ROOT / e['module']).is_file()]
    found += [f'skipped without a platform_skips.json entry: {s}' for s in _unregistered]
    found += [f'{module} must run on the native stack ({why}), and no test of it ran'
              for module, why in sorted(_MUST_RUN.items()) if _asked_for(module) and not _ran.get(module)]
    return found


def pytest_sessionfinish(session, exitstatus):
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
