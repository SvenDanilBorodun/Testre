# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The record-rule stamp of a dataset (release 2.41.6, SPEC-2.41.6 §3 V/S, WP-3b).

A ``grid`` session stamps the dataset it creates with exactly
``{"v":1,"record_rule":"grid"}`` at ``meta/edubotics_record_rule.json``; no file
means ``phase``; anything else is unreadable (None) and never raises. Resuming
across rules is refused on proof only; Daten carries the stamp and never merges
two rules (the ninth merge check ``record_rule``).
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from ntfs_like import NtfsLike, WindowsOpen
from physical_ai_server import record_rule as R
from physical_ai_server.utils import platform_compat as PC

STAMP = 'meta/edubotics_record_rule.json'
GRID = b'{"v":1,"record_rule":"grid"}'
LATER = b'{"v": 2, "record_rule": "future"}\n'


def _dataset(root):
    (root / 'meta').mkdir(parents=True)
    (root / 'meta' / 'info.json').write_text('{"codebase_version": "v3.0"}', encoding='utf-8')
    return root


def _stamp(root, value):
    data = value if isinstance(value, bytes) else json.dumps(value).encode('utf-8')
    (root / STAMP).write_bytes(data)
    return data


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}


# ── the contract values ───────────────────────────────────────────────────────

def test_the_contract_values():
    assert R.RULES == ('phase', 'grid')
    assert R.ENV_VAR == 'EDUBOTICS_RECORD_RULE'
    assert R.STAMP_RELPATH == STAMP
    assert R.STAMP_VERSION == 1
    assert R.STAMP_MAX_BYTES == 4096
    assert R._TMP_NAME == '.edubotics_record_rule.json.tmp'


# ── the writer ────────────────────────────────────────────────────────────────

def test_write_stamp_writes_exactly_the_grid_bytes(tmp_path):
    root = _dataset(tmp_path / 'ds')
    R.write_stamp(root, 'grid')
    assert (root / STAMP).read_bytes() == GRID
    assert not (root / '.edubotics_record_rule.json.tmp').exists()
    assert sorted(_tree(root)) == ['meta/edubotics_record_rule.json', 'meta/info.json']


@pytest.mark.parametrize('rule', ['phase', None, 'GRID', 'slot', '', 1])
def test_write_stamp_refuses_every_other_rule_and_writes_nothing(tmp_path, rule):
    root = _dataset(tmp_path / 'ds')
    before = _tree(root)
    with pytest.raises(ValueError):
        R.write_stamp(root, rule)
    assert _tree(root) == before
    assert not (root / '.edubotics_record_rule.json.tmp').exists()


# ── the reader ────────────────────────────────────────────────────────────────

def test_no_stamp_reads_phase_and_the_grid_stamp_reads_grid(tmp_path):
    root = _dataset(tmp_path / 'ds')
    assert R.dataset_rule(root) == 'phase'
    _stamp(root, GRID)
    assert R.dataset_rule(root) == 'grid'
    _stamp(root, b'{ "record_rule" : "grid", "v" : 1 }\n')      # any valid JSON of the schema
    assert R.dataset_rule(root) == 'grid'


@pytest.mark.parametrize('value', [
    {'v': 1, 'record_rule': 'grid', 'extra': 1},
    {'v': 1},
    {'record_rule': 'grid'},
    {'v': 2, 'record_rule': 'grid'},
    {'v': '1', 'record_rule': 'grid'},
    {'v': True, 'record_rule': 'grid'},
    {'v': 1.0, 'record_rule': 'grid'},
    {'v': 1, 'record_rule': 'slot'},
    {'v': 1, 'record_rule': 'GRID'},
    {'v': 1, 'record_rule': None},
    ['grid'],
    'grid',
    b'not json',
    b'\xff\xfe',
    b'',
])
def test_anything_else_is_unreadable_and_never_raises(tmp_path, value):
    root = _dataset(tmp_path / 'ds')
    data = value if isinstance(value, bytes) else json.dumps(value).encode('utf-8')
    (root / STAMP).write_bytes(data)
    assert R.dataset_rule(root) is None


def test_a_stamp_that_names_phase_reads_phase(tmp_path):
    # Never written (a phase dataset carries no stamp), but a known rule.
    root = _dataset(tmp_path / 'ds')
    _stamp(root, {'v': 1, 'record_rule': 'phase'})
    assert R.dataset_rule(root) == 'phase'


def test_a_4097_byte_file_is_refused_unread(tmp_path):
    root = _dataset(tmp_path / 'ds')
    (root / STAMP).write_bytes(GRID + b' ' * (4097 - len(GRID)))
    assert (root / STAMP).stat().st_size == 4097
    assert R.dataset_rule(root) is None
    (root / STAMP).write_bytes(GRID + b' ' * (4096 - len(GRID)))
    assert R.dataset_rule(root) == 'grid'


def test_a_deeply_nested_4kb_array_is_unreadable(tmp_path):
    root = _dataset(tmp_path / 'ds')
    (root / STAMP).write_bytes(b'[' * 4096)
    assert R.dataset_rule(root) is None
    (root / STAMP).write_bytes(b'[' * 2048 + b']' * 2048)
    assert R.dataset_rule(root) is None


def test_a_symlink_a_directory_and_a_fifo_are_unreadable(tmp_path):
    other = _dataset(tmp_path / 'other')
    _stamp(other, GRID)
    root = _dataset(tmp_path / 'ds')
    os.symlink(other / STAMP, root / STAMP)
    assert R.dataset_rule(root) is None
    os.unlink(root / STAMP)
    (root / STAMP).mkdir()
    assert R.dataset_rule(root) is None
    os.rmdir(root / STAMP)
    if hasattr(os, 'mkfifo'):
        os.mkfifo(root / STAMP)
        assert R.dataset_rule(root) is None          # never blocks on the FIFO


def test_a_meta_folder_outside_the_dataset_is_unreadable_and_never_written(tmp_path):
    outside = _dataset(tmp_path / 'outside')
    _stamp(outside, GRID)
    root = tmp_path / 'ds'
    root.mkdir()
    os.symlink(outside / 'meta', root / 'meta')
    assert R.dataset_rule(root) is None
    with pytest.raises(ValueError):
        R.write_stamp(root, 'grid')
    with pytest.raises(ValueError):
        R.copy_stamp_bytes(outside, root)


def test_write_stamp_on_a_platform_without_directory_fsync(tmp_path, monkeypatch):
    """C5-05: on Windows every Start of a new dataset failed here, after the stamp was written."""
    root, copy = _dataset(tmp_path / 'ds'), _dataset(tmp_path / 'copy')
    opened = WindowsOpen(monkeypatch)
    R.write_stamp(root, 'grid')
    assert R.dataset_rule(root) == 'grid' and R.copy_stamp([root], copy) and R.dataset_rule(copy) == 'grid'
    assert opened.text == [], 'opened without O_BINARY'


def test_on_windows_a_held_stamp_is_an_error_and_never_unknown(tmp_path, monkeypatch):
    """„Unknown“ refuses nothing: a ``phase`` session was recorded into a ``grid`` dataset, for good."""
    root = _dataset(tmp_path / 'ds')
    R.write_stamp(root, 'grid')
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    with NtfsLike(shut=[root / R.STAMP_RELPATH]), pytest.raises(PermissionError):
        R.dataset_rule(root, PC.unreadable)
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', False)
    with NtfsLike(shut=[root / R.STAMP_RELPATH]):
        assert R.dataset_rule(root, PC.unreadable) is None, 'POSIX reads tolerantly, as before'
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    assert R.dataset_rule(root) == 'grid' and R.dataset_rule(_dataset(tmp_path / 'other')) == 'phase'
    (root / R.STAMP_RELPATH).write_text('{', encoding='utf-8')
    assert R.dataset_rule(root) is None, 'a damaged one is still unknown'


# ── the resume rule ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('then,now,refused', [
    ('phase', 'grid', True),
    ('grid', 'phase', True),
    ('phase', 'phase', False),
    ('grid', 'grid', False),
    (None, 'grid', False),
    ('grid', None, False),
    (None, None, False),
    ('slot', 'grid', False),
    ('grid', 'slot', False),
])
def test_resume_refused_only_on_proof(then, now, refused):
    assert R.resume_refused(then, now) is refused


# ── the variable ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('value,rule', [
    (None, 'grid'), ('', 'grid'), ('grid', 'grid'), ('GRID', 'grid'), (' "grid" ', 'grid'),
    ('phases', 'grid'), ('off', 'grid'), ('0', 'grid'), (b'phase', 'grid'), (1, 'grid'),
    ('phase', 'phase'), ('Phase', 'phase'), (' "phase"\n', 'phase'), ("'phase'", 'phase'),
    ('\tPHASE\v', 'phase'),
])
def test_rule_from_env(value, rule):
    assert R.rule_from_env(value) == rule


# ── the copy (Daten) ──────────────────────────────────────────────────────────

def test_one_source_is_copied_byte_for_byte(tmp_path):
    a = _dataset(tmp_path / 'a')
    out = _dataset(tmp_path / 'out')
    for data in (GRID, LATER):
        _stamp(a, data)
        assert R.copy_stamp([a], out) is True
        assert (out / STAMP).read_bytes() == data
    b = _dataset(tmp_path / 'b')
    out2 = _dataset(tmp_path / 'out2')
    assert R.copy_stamp([b], out2) is False
    assert not (out2 / STAMP).exists()
    assert not list(tmp_path.rglob('.edubotics_record_rule.json.tmp'))


def test_several_sources_carry_their_common_rule(tmp_path):
    a, b = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b')
    out = _dataset(tmp_path / 'out')
    assert R.copy_stamp([a, b], out) is False                    # two stampless: phase, nothing
    assert not (out / STAMP).exists()
    _stamp(a, GRID)
    _stamp(b, b'{ "v": 1, "record_rule": "grid" }')
    assert R.copy_stamp([a, b], out) is True                      # two grid: the grid stamp
    assert (out / STAMP).read_bytes() == GRID


@pytest.mark.parametrize('second', [None, LATER, b'{broken'])
def test_a_grid_and_another_source_raise_and_write_nothing(tmp_path, second):
    a, b = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b')
    out = _dataset(tmp_path / 'out')
    _stamp(a, GRID)
    if second is not None:
        _stamp(b, second)
    with pytest.raises(ValueError):
        R.copy_stamp([a, b], out)
    assert not (out / STAMP).exists()


# ── module purity ─────────────────────────────────────────────────────────────

def test_the_module_imports_only_the_stdlib_it_needs():
    tree = ast.parse(Path(R.__file__).read_text(encoding='utf-8'))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, 'no relative (package) import'
            imported.add((node.module or '').split('.')[0])
    assert imported == {'__future__', 'json', 'os', 'pathlib', 'stat'}


# ── the ninth merge check and the library field (need pyarrow/PyAV) ──────────

@pytest.fixture()
def engine():
    pytest.importorskip('av')
    pytest.importorskip('pyarrow')
    pytest.importorskip('numpy')
    from physical_ai_server.data_processing import v3_surgery as V
    from test_v3_surgery_layout import build_dataset
    return V, build_dataset


def _checks(V, sources):
    return dict((cid, ok) for ok, cid in V.check_compatible([V.Source(s) for s in sources]))


def test_check_compatible_has_nine_checks_ending_in_record_rule(engine, tmp_path):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    pairs = V.check_compatible([V.Source(a), V.Source(b)])
    assert [cid for _, cid in pairs] == list(V.MERGE_CHECKS)
    assert V.MERGE_CHECKS[-1] == 'record_rule' and len(V.MERGE_CHECKS) == 9
    assert all(ok for ok, _ in pairs), 'two stampless sources pass every check'


def test_one_source_is_never_refused_for_its_rule(engine, tmp_path):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    for value in (LATER, b'{broken', GRID):
        _stamp(a, value)
        assert _checks(V, [a])['record_rule'] is True, value


@pytest.mark.parametrize('stamp_a,stamp_b,ok', [
    (None, None, True),
    (GRID, GRID, True),
    (GRID, None, False),
    (None, GRID, False),
    (GRID, b'{broken', False),
    (None, LATER, False),
])
def test_two_sources_must_share_one_readable_rule(engine, tmp_path, stamp_a, stamp_b, ok):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    for root, value in ((a, stamp_a), (b, stamp_b)):
        if value is not None:
            _stamp(root, value)
    checks = _checks(V, [a, b])
    assert checks['record_rule'] is ok
    assert all(v for c, v in checks.items() if c != 'record_rule'), 'only the ninth check judges the rule'


def test_assemble_refuses_two_record_rules_before_lerobot(engine, tmp_path, monkeypatch):
    import sys
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    _stamp(a, GRID)
    monkeypatch.setitem(sys.modules, 'lerobot', None)
    with pytest.raises(V.SurgeryError) as e:
        V.assemble(tmp_path / 'out', [(V.Source(a), 0), (V.Source(b), 0)], 'lena/out')
    assert (e.value.code, e.value.detail) == ('incompatible', 'record_rule')
    assert not (tmp_path / 'out').exists()


def test_every_local_entry_names_its_record_rule(engine, tmp_path):
    V, build = engine
    from physical_ai_server.daten import library as L
    ns = tmp_path / 'lena-schmidt'
    build(ns / 'omx_f_phase', lengths=(20,))
    _stamp(build(ns / 'omx_f_grid', lengths=(20,)), GRID)
    _stamp(build(ns / 'omx_f_unread', lengths=(20,)), b'{broken')
    (ns / 'omx_f_noinfo' / 'meta').mkdir(parents=True)
    lib = L.Library(root=tmp_path, robot_type='omx_f', clip_tmp_dir=tmp_path / 'clips')
    rules = {e['name']: e['record_rule'] for e in lib.scan(['lena-schmidt'])}
    assert rules == {'omx_f_phase': 'phase', 'omx_f_grid': 'grid', 'omx_f_unread': None,
                     'omx_f_noinfo': 'phase'}
    assert all(r in ('phase', 'grid', None) for r in rules.values())
