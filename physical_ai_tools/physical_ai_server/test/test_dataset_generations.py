#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A dataset stored in generations (spec C, C5-05): how Windows keeps a student's recordings.

``dataset_paths`` says which folder a dataset is, ``hub_sync`` swaps it by replacing one pointer file. This module
attacks that swap with the real functions, on every platform, through the seam
``platform_compat.DATASET_GENERATIONS``:

* a transaction that dies before each of its changes of the disk (``swap_steps.py``, a process ended there with no
  handler run), with and without another program holding the dataset's files as NTFS holds them (``ntfs_like.py``):
  the dataset is at once the old content or the new one, whole, and the recovery leaves exactly one folder;
* a pointer that is missing, empty, damaged or names nothing; a full disk; a second writer; a plain folder from
  before generations; names that collide with the layout or are too long for Windows.
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import types
from xml.etree import ElementTree

import pytest

from ntfs_like import NtfsLike, refusal
from physical_ai_server.data_processing import data_editor_v3 as E
from physical_ai_server.data_processing import dataset_paths as P
from physical_ai_server.data_processing import dataset_sync as S
from physical_ai_server.data_processing import hub_sync as H
from physical_ai_server.utils import platform_compat as PC
import swap_steps

PARENT = Path(__file__).resolve().parents[1]
STEPS = Path(swap_steps.__file__)
FILES = swap_steps.FILES
DIED = 9
SUITES_BOUND_S = 1200.0


@pytest.fixture(autouse=True)
def generations(monkeypatch):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.2)


@pytest.fixture()
def ns(tmp_path):
    folder = tmp_path / 'Jürgen' / 'lena-schmidt'
    folder.mkdir(parents=True)
    return folder


def make(ns, name='ds', n=1, content='old', pointer=True):
    """A dataset as an earlier edit left it: its generation, the pointer, its record."""
    root = P.generation_dir(ns / name, n)
    swap_steps.fill(root, content)
    if pointer:
        P.pointer_path(ns / name).write_text(str(n))
    S.write_record(root, swap_steps.record(root, content))
    return root


def content(logical):
    """What a reader of the dataset finds: its content when every file is there and of
    ONE state, None when there is no dataset, else 'BROKEN'."""
    root = P.dataset_dir(logical)
    if not root.is_dir():
        return None
    found = {(root / f).read_text().strip() if (root / f).is_file() else None for f in FILES}
    return found.pop() if len(found) == 1 and None not in found else 'BROKEN'


def beside(ns, name='ds'):
    """Every file and folder of the dataset in its namespace folder, the lock file aside."""
    return sorted(n for n in os.listdir(ns) if n.strip('.').startswith(f'{name}.') or n == name)


def settled(ns, name, want):
    """After the recovery: one folder, its pointer, its own record, nothing else."""
    logical = ns / name
    n = P.live_generation(logical)
    names = beside(ns, name)
    if want is None:
        return names == []
    return (content(logical) == want and P.read_pointer(logical) == n
            and S.read_record(logical)['display_name'] == want
            and names == sorted([f'{name}.gen-{n}', f'{name}.current', f'{name}.sync.json']))


def run_steps(ns, what, die_at=0, held=(), layout='1'):
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(STEPS), layout, str(ns), what, str(die_at),
                          *map(str, held)], capture_output=True, text=True, timeout=120)
    assert out.returncode in (0, DIED), out.stderr
    return out


def every_crash(tmp_path, what, prepare, held=lambda ns: (), layout='1'):
    """``[(step, namespace folder)]``: ``what`` run once for each of its steps on a fresh copy, dead before it."""
    whole = tmp_path / 'whole' / 'lena-schmidt'
    whole.mkdir(parents=True)
    prepare(whole)
    steps = json.loads(run_steps(whole, what, held=held(whole), layout=layout).stdout.splitlines()[-1])['steps']
    assert steps > 5, 'the hook saw no transaction'

    def one(n):
        folder = tmp_path / f'step-{n}' / 'lena-schmidt'
        folder.mkdir(parents=True)
        prepare(folder)
        assert run_steps(folder, what, n, held(folder), layout).returncode == DIED, f'step {n} was not reached'
        for unwritten in folder.glob('.*.tmp'):                         # as on POSIX: nothing ever reads one
            unwritten.unlink()
        return n, folder
    with ThreadPoolExecutor(8) as pool:
        return [(0, whole), *pool.map(one, range(1, steps + 1))]


# ── which folder a dataset is ─────────────────────────────────────────────────

def test_without_generations_every_path_is_the_dataset_itself(monkeypatch, ns):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', False)
    for name in ('ds', 'ds.gen-3'):
        assert P.dataset_dir(ns / name) == P.logical_path(ns / name) == P.live_dir(ns / name) == ns / name
        assert H.build_dir(ns / name, '.tmp_edit') == ns / f'{name}.tmp_edit'
        assert S.record_path(ns / name) == ns / f'{name}.sync.json'


def test_a_new_dataset_is_generation_1_and_needs_no_pointer(ns):
    root = P.dataset_dir(ns / 'ds')
    assert root == ns / 'ds.gen-1' and not root.exists()
    swap_steps.fill(root, 'recorded')                                   # the recorder makes it
    assert P.dataset_dir(ns / 'ds') == root and content(ns / 'ds') == 'recorded'
    assert S.listed_names(ns) == ['ds']


def test_the_siblings_carry_the_datasets_own_name_whatever_folder_is_given(ns):
    for path in (ns / 'ds', ns / 'ds.gen-4'):
        assert S.folder_id(path) == 'lena-schmidt/ds'
        assert [p(path).name for p in (S.record_path, S.record_next_path, S.session_marker_path, S.lock_path,
                                       S.journal_path)] == \
            ['ds.sync.json', '.ds.sync.next.json', 'ds.session.json', '.ds.lock', '.ds.journal.json']


def test_a_list_names_a_dataset_once_and_nothing_else_of_it(ns):
    make(ns, n=3)
    swap_steps.fill(ns / 'ds.gen-2', 'held by a reader')
    build = H.build_dir(ns / 'ds', '')
    H.begin_build(build)
    build.mkdir()
    swap_steps.fill(ns / 'plain', 'from before generations')
    P.mark_path(ns / 'half.gen-1').touch()
    (ns / 'half.gen-1').mkdir()                                         # a first download that is running
    (ns / 'ds.tmp_keep').mkdir()
    assert sorted(S.listed_names(ns)) == ['ds', 'plain']


def test_a_name_with_another_case_is_the_same_dataset_where_the_disk_says_so(monkeypatch, ns):
    make(ns, 'Wuerfel', pointer=False)
    monkeypatch.setattr(os.path, 'normcase', str.lower)                 # Windows
    assert P.dataset_dir(ns / 'wuerfel').name.lower() == 'wuerfel.gen-1'
    assert P.live_generation(ns / 'wuerfel') == 1


@pytest.mark.parametrize('damage', [None, '', ' \n', '1\x00', 'gen-2', '-2', '7', '2 2', '9' * 40, 'zwei', '\ufeff2'])
def test_a_damaged_pointer_hides_no_recording(ns, damage):
    """Missing, empty, cut short, or a number whose folder is not there: the newest finished generation."""
    root = make(ns, n=2)
    swap_steps.fill(ns / 'ds.gen-1', 'older, held by a reader')
    unfinished = ns / 'ds.gen-3'
    P.mark_path(unfinished).touch()
    swap_steps.fill(unfinished, 'half')
    pointer = P.pointer_path(ns / 'ds')
    pointer.unlink()
    if damage is not None:
        pointer.write_text(damage, encoding='utf-8')
    assert P.dataset_dir(ns / 'ds') == root and content(ns / 'ds') == 'old'
    H.recover(ns / 'ds')
    assert P.read_pointer(ns / 'ds') == 2 and content(ns / 'ds') == 'old', 'the recovery writes the pointer again'
    assert (ns / 'ds.gen-1').is_dir(), 'and removes nothing it cannot prove to be rest without a pointer'
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'old')


def test_a_pointer_that_names_a_vanished_folder_falls_back_and_its_number_is_never_used_again(ns):
    make(ns, n=2)
    P.pointer_path(ns / 'ds').write_text('5')
    assert P.dataset_dir(ns / 'ds') == ns / 'ds.gen-2'
    build = H.build_dir(ns / 'ds', '')
    assert build == ns / 'ds.gen-6'
    P.pointer_path(ns / 'fresh').write_text('1')                        # the folder of a dataset someone removed
    assert P.dataset_dir(ns / 'fresh') == ns / 'fresh.gen-2', 'an unfinished build is never what a pointer names'


def test_no_number_in_a_pointer_leads_to_a_folder_the_rule_does_not_know(ns):
    make(ns)
    for text in ('999999999', '9' * 40):
        P.pointer_path(ns / 'ds').write_text(text)
        build = H.build_dir(ns / 'ds', '')
        assert P.logical_path(build) == ns / 'ds' and len(build.name) < 20


def test_a_new_recording_never_gets_a_marked_name(ns):
    P.mark_path(ns / 'ds.gen-1').touch()                                # left by a delete another program disturbed
    root = P.dataset_dir(ns / 'ds')
    swap_steps.fill(root, 'recorded')
    H.recover(ns / 'ds')
    assert content(ns / 'ds') == 'recorded'


def test_a_link_is_no_generation(ns, tmp_path):
    outside = tmp_path / 'outside'
    swap_steps.fill(outside, 'foreign')
    (ns / 'ds.gen-1').symlink_to(outside, target_is_directory=True)
    P.pointer_path(ns / 'ds').write_text('1')
    assert not P.dataset_dir(ns / 'ds').exists() and S.listed_names(ns) == []


# ── names ─────────────────────────────────────────────────────────────────────

def test_a_name_that_looks_like_a_generation_is_refused(ns):
    """`x.gen-2` would be the second generation of `x`: two recordings in one folder."""
    with pytest.raises(P.DatasetPathError, match='gen-'):
        P.dataset_dir(ns / 'omx_f_x.gen-2')
    for fine in ('omx_f_x.gen-', 'omx_f_x.gen-2b', 'omx_f_x-gen-2', 'omx_f_x.gen-0'):
        assert P.logical_path(P.dataset_dir(ns / fine)) == ns / fine


def test_a_name_too_long_for_windows_is_refused_before_anything_is_recorded(monkeypatch, tmp_path):
    ns = tmp_path / 'u'
    ns.mkdir()
    monkeypatch.setattr(PC, 'MAX_PATH_CHARS', 240)
    room = 240 - len(str(ns / 'x.gen-1' / P._LONGEST_FILE)) + 1
    longest = 'n' * room
    assert len(str(P.dataset_dir(ns / longest) / P._LONGEST_FILE)) == 240
    with pytest.raises(P.DatasetPathError, match='zu lang'):
        P.dataset_dir(ns / (longest + 'n'))
    swap_steps.fill(ns / (longest + 'n.gen-1'), 'there already')
    assert P.dataset_dir(ns / (longest + 'n')).is_dir(), 'a dataset that exists is never refused'


def test_no_folder_of_a_dataset_is_a_device_name(monkeypatch, ns):
    """S9: `NUL`, `CON` … are devices on Windows; a generation of a real dataset name never is one."""
    for name in ('v1_studio_con', 'omx_f_nul', 'omx_f_com1', 'omx_f_aux.x'):
        for path in (P.generation_dir(ns / name, 1), P.pointer_path(ns / name), P.mark_path(ns / f'{name}.gen-1')):
            assert not P.is_windows_device_name(path.name)
    monkeypatch.setattr(P, '_judges_device_names', lambda: True)
    with pytest.raises(P.DatasetPathError):
        P.safe_child(ns, 'con')
    with pytest.raises(P.DatasetPathError):
        P.confine(ns / 'con.gen-1', ns)


# ── a crash before every single step ─────────────────────────────────────────

def _held(ns):
    """Another program has the dataset's parquet and mp4 open."""
    return [ns / 'ds.gen-1' / f for f in FILES[1:]]


@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_swap_that_dies_anywhere_leaves_the_old_content_or_the_new_one(tmp_path, held):
    seen = set()
    for step, ns in every_crash(tmp_path, 'swap', make, held):
        now = content(ns / 'ds')
        assert now in ('old', 'new'), f'step {step}: {now}'
        assert S.listed_names(ns) == ['ds'], step
        H.recover(ns / 'ds')
        assert settled(ns, 'ds', now), f'step {step}: {beside(ns)}'
        seen.add(now)
    assert seen == {'old', 'new'}


def test_a_first_download_that_dies_anywhere_is_whole_or_not_there(tmp_path):
    seen = set()
    for step, ns in every_crash(tmp_path, 'new', lambda ns: None):
        now = content(ns / 'fresh')
        assert now in (None, 'new'), f'step {step}: {now}'
        assert S.listed_names(ns) == ([] if now is None else ['fresh']), step
        H.recover(ns / 'fresh')
        assert settled(ns, 'fresh', now), f'step {step}: {beside(ns, "fresh")}'
        seen.add(now)
    assert seen == {None, 'new'}


@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_split_that_dies_anywhere_loses_no_episode_and_is_all_or_nothing(tmp_path, held):
    ends = set()
    for step, ns in every_crash(tmp_path, 'split', make, held):
        now = (content(ns / 'ds'), content(ns / 'part'))
        assert now in {('old', None), ('old', 'part'), ('rest', 'part')}, f'step {step}: {now}'
        E.recover_split(ns / 'ds')
        H.recover(ns / 'ds')
        H.recover(ns / 'part')
        end = (content(ns / 'ds'), content(ns / 'part'))
        assert end in {('old', None), ('rest', 'part')}, f'step {step}: {end}'
        assert settled(ns, 'ds', end[0]) and settled(ns, 'part', end[1]), f'step {step}: {os.listdir(ns)}'
        ends.add(end)
    assert len(ends) == 2


@pytest.mark.parametrize('pointer', [True, False], ids=['pointer', 'recorded, no pointer'])
@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_delete_that_dies_anywhere_leaves_the_dataset_whole_or_gone(tmp_path, held, pointer):
    def prepare(ns):
        make(ns, n=2, pointer=pointer)
        swap_steps.fill(ns / 'ds.gen-1', 'older')                       # what another program still held
        if pointer:
            swap_steps.fill(ns / 'ds', 'plain')                         # the adopted folder, still held
    ends = set()
    for step, ns in every_crash(tmp_path, 'delete', prepare, held):
        now = content(ns / 'ds')
        assert now in (None, 'old'), f'step {step}: {now}'
        H.recover(ns / 'ds')
        assert content(ns / 'ds') == now, f'step {step}: the recovery brought back or lost the dataset'
        H.recover(ns / 'ds')
        if now is None:
            assert not [n for n in beside(ns) if n.startswith('ds.gen') or n == 'ds'], f'step {step}: {beside(ns)}'
        ends.add(now)
    assert ends == {None, 'old'}


def test_a_recovery_that_dies_anywhere_is_finished_by_the_next_one(tmp_path):
    """The two states a recovery has work in: after the pointer, and with a split's journal."""
    def half_swapped(ns):
        make(ns)
        new = swap_steps.build(ns / 'ds', 'new')
        S.write_json_atomic(S.record_next_path(ns / 'ds'), {'record': swap_steps.record(new, 'new'), 'generation': 2})
        H.point_to(ns / 'ds', 2)

    def journaled(ns):
        make(ns)
        rest, part = swap_steps.build(ns / 'ds', 'rest'), swap_steps.build(ns / 'part', 'part')
        S.write_json_atomic(S.journal_path(ns / 'ds'), {
            'op': 'split', 'path': str(rest), 'new': str(part),
            'records': {'path': swap_steps.record(rest, 'rest'), 'new': swap_steps.record(part, 'part')}})
    for prepare, want in ((half_swapped, {'ds': 'new', 'part': None}), (journaled, {'ds': 'rest', 'part': 'part'})):
        for step, ns in every_crash(tmp_path / prepare.__name__, 'recover', prepare):
            assert content(ns / 'ds') in ('old', want['ds']), step
            E.recover_split(ns / 'ds')
            for name in ('ds', 'part'):
                H.recover(ns / name)
                assert settled(ns, name, want[name]), f'step {step}: {os.listdir(ns)}'


def test_the_two_renames_lose_the_name_where_the_pointer_does_not(tmp_path):
    """Why Windows does not get today's swap. The real ``swap_in`` with the seam off: a crash between its two
    renames leaves no dataset of that name until the next start, and with a file of it held open NTFS refuses the
    first rename, so no edit ever lands. With the pointer neither happens (the tests above, the same steps)."""
    def prepare(ns):
        swap_steps.fill(ns / 'ds', 'old')
    lost = [step for step, ns in every_crash(tmp_path, 'swap', prepare, layout='0') if not (ns / 'ds').is_dir()]
    assert lost, 'today there is a moment without the dataset'
    held = tmp_path / 'held' / 'lena-schmidt'
    held.mkdir(parents=True)
    prepare(held)
    refused = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(STEPS), '0', str(held), 'swap', '0',
                              str(held / 'ds' / FILES[2])], capture_output=True, text=True, timeout=120)
    assert refused.returncode == 1 and 'refused like NTFS' in refused.stderr
    assert (held / 'ds' / FILES[0]).read_text() == 'old\n'


# ── another program, a second writer, a full disk ─────────────────────────────

def _swap(ns, want='new', **k):
    build = swap_steps.build(ns / 'ds', want)
    H.swap_in(build, P.dataset_dir(ns / 'ds'), swap_steps.record(build, want), '.tmp_edit', '.bak_edit', **k)


def test_a_reader_keeps_its_generation_and_it_goes_once_nobody_holds_it(ns):
    old = make(ns)
    with NtfsLike(_held(ns)) as disk:
        with open(old / FILES[1], encoding='utf-8') as reader:
            _swap(ns)
            assert content(ns / 'ds') == 'new' and reader.read() == 'old\n'
        assert disk.refused and (old / FILES[1]).is_file(), 'the held files stay'
        for n in range(3):                                              # and edits go on beside it
            _swap(ns, f'new{n}')
        assert content(ns / 'ds') == 'new2' and S.listed_names(ns) == ['ds']
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'new2')


def test_a_pointer_another_program_holds_fails_the_swap_and_changes_nothing(ns):
    make(ns)
    with NtfsLike([P.pointer_path(ns / 'ds')]):
        with pytest.raises(PermissionError) as refused:
            _swap(ns)
        assert PC.is_busy(refused.value)
        with pytest.raises(PermissionError):
            H.delete_dataset(ns / 'ds')
    assert content(ns / 'ds') == 'old' and beside(ns) == ['ds.current', 'ds.gen-1', 'ds.sync.json']
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'old')


def test_an_old_journal_never_moves_a_pointer_back(ns, monkeypatch):
    """A split that died before its last step, the journal's removal, and an edit since then, while a reader holds
    every file of the split's output: the next start must not bring that output back."""
    make(ns)
    rest, new = swap_steps.build(ns / 'ds', 'rest'), swap_steps.build(ns / 'part', 'part')
    records = {'path': swap_steps.record(ns / 'ds', 'rest'), 'new': swap_steps.record(ns / 'part', 'part')}
    E._promote_split(rest, new, records, E._default_logger())
    S.write_json_atomic(S.journal_path(rest), {'op': 'split', 'path': str(rest), 'new': str(new), 'records': records})
    with NtfsLike([rest / f for f in FILES]):
        _swap(ns)
        assert E.recover_split(ns / 'ds') == 'back'
    assert content(ns / 'ds') == 'new' and content(ns / 'part') == 'part' and not S.journal_path(rest).exists()


def test_a_split_that_cannot_move_the_old_pointer_takes_the_new_dataset_back(ns):
    make(ns)
    rest, part = swap_steps.build(ns / 'ds', 'rest'), swap_steps.build(ns / 'part', 'part')
    with NtfsLike([P.pointer_path(ns / 'ds')]):
        with pytest.raises(E.DataEditError, match='anderen Programm benutzt'):
            E._promote_split(rest, part, {'path': swap_steps.record(rest, 'rest'), 'new': swap_steps.record(part, 'part')},
                             E._default_logger())
    assert content(ns / 'ds') == 'old' and settled(ns, 'part', None) and not rest.exists()
    assert E.recover_split(ns / 'ds') is None
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'old')


def test_a_split_that_failed_is_never_rolled_forward_over_a_later_recording(ns):
    """The journal could not be removed when the split was taken back; the student recorded on. The next start must
    not point the dataset at the split's half-removed output."""
    old = make(ns)
    rest, part = swap_steps.build(ns / 'ds', 'rest'), swap_steps.build(ns / 'part', 'part')
    S.write_json_atomic(S.journal_path(ns / 'ds'), {
        'op': 'split', 'path': str(rest), 'new': str(part),
        'records': {'path': swap_steps.record(rest, 'rest'), 'new': swap_steps.record(part, 'part')}})
    (rest / FILES[2]).unlink()
    swap_steps.fill(old, 'recorded on')
    assert E.recover_split(ns / 'ds') == 'back'
    H.recover(ns / 'ds')
    assert content(ns / 'ds') == 'recorded on' and not S.journal_path(ns / 'ds').exists()


def test_a_build_never_starts_before_the_pointer_names_todays_content(ns):
    """A recorded dataset has no pointer yet. Were its first edit's mark lost (a cleaning tool), the half-built folder
    would be the newest one without a mark."""
    make(ns, pointer=False)
    build = swap_steps.build(ns / 'ds', 'half')
    P.mark_path(build).unlink()
    assert P.read_pointer(ns / 'ds') == 1 and content(ns / 'ds') == 'old'


def test_only_a_generation_is_ever_pointed_at(ns):
    make(ns)
    swap_steps.fill(ns / 'ds.tmp_edit', 'new')
    with pytest.raises(ValueError):
        H.swap_in(ns / 'ds.tmp_edit', ns / 'ds.gen-1', None, '.tmp_edit', '.bak_edit')
    assert content(ns / 'ds') == 'old' and P.read_pointer(ns / 'ds') == 1


@pytest.mark.parametrize('stamp', ['_scene_provenance', '_record_rule'])
def test_a_stamp_another_program_holds_is_written_again(ns, monkeypatch, stamp):
    """The scanner opens the temporary file the moment it was written; without a second try the edit failed."""
    root = make(ns)
    tries, load = [], E._load_sibling

    class Engine:
        SurgeryError = E.DataEditError
        assemble = staticmethod(lambda out, parts, repo_id, progress: swap_steps.fill(out, 'new'))
        verify_or_raise = staticmethod(lambda out, parts: None)

    def held_twice(sources, out):
        tries.append(sources)
        if len(tries) < 3:
            raise refusal(32, out)
    monkeypatch.setattr(E, '_load_sibling', lambda package, name: Engine if name == 'v3_surgery' else load(package, name))
    monkeypatch.setattr(E, stamp, lambda: types.SimpleNamespace(copy_stamp=held_twice))
    E._build(H.build_dir(root, ''), [(types.SimpleNamespace(root=root), 0)], 'lena-schmidt/ds', None, E._default_logger())
    assert len(tries) == 3


def test_a_folder_another_program_holds_keeps_its_mark_until_it_is_gone(ns):
    """Without its mark a half-built folder were the newest generation the moment the pointer is damaged."""
    make(ns)
    build = swap_steps.build(ns / 'ds', 'half')
    with NtfsLike([build / FILES[2]]):
        H.discard(build)
        H.recover(ns / 'ds')
    P.pointer_path(ns / 'ds').write_text('')
    assert build.is_dir() and content(ns / 'ds') == 'old'
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'old')


def test_the_crash_marker_goes_only_with_the_content_it_warns_about(ns):
    old = make(ns)
    S.session_marker_path(old).write_text('{}')
    H.discard(swap_steps.build(ns / 'ds', 'half'))
    H.recover(ns / 'ds')
    assert S.session_marker_path(old).exists()
    build = swap_steps.build(ns / 'ds', 'new')
    H.swap_in(build, old, swap_steps.record(build, 'new'), '.tmp_edit', '.bak_edit')
    assert not S.session_marker_path(old).exists() and settled(ns, 'ds', 'new')


def test_the_recovery_removes_the_copies_a_keep_both_left(ns):
    make(ns)
    copies = [H.tmp_path_of(P.dataset_dir(ns / 'ds'), mode) for mode in ('keep', 'base')]
    assert [c.name for c in copies] == ['ds.tmp_keep', 'ds.tmp_base']
    for copy in copies:
        swap_steps.fill(copy, 'copy')
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'old')


def test_a_failure_after_the_pointer_never_removes_the_dataset(ns, monkeypatch):
    make(ns)
    monkeypatch.setattr(H, '_promote_next', lambda *a: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'disk full')))
    _swap(ns)
    assert content(ns / 'ds') == 'new', 'the new content stands'
    H.discard(P.dataset_dir(ns / 'ds'))                                 # what a failing download calls on its build
    assert content(ns / 'ds') == 'new'
    monkeypatch.undo()
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    H.recover(ns / 'ds')
    assert settled(ns, 'ds', 'new'), 'the next stage or start promotes the record'


@pytest.mark.parametrize('failing', ['pointer', 'record', 'mark'])
def test_a_full_disk_leaves_the_old_content(ns, monkeypatch, failing):
    make(ns)
    full = OSError(errno.ENOSPC, 'No space left on device')
    real_write, real_touch = S.write_json_atomic, Path.touch
    names = {'pointer': 'ds.current', 'record': '.ds.sync.next.json'}

    def write(path, obj):
        if Path(path).name == names.get(failing):
            raise full
        real_write(path, obj)

    def touch(self, *a, **k):
        if failing == 'mark':
            raise full
        real_touch(self, *a, **k)
    monkeypatch.setattr(S, 'write_json_atomic', write)
    monkeypatch.setattr(Path, 'touch', touch)
    with pytest.raises(OSError, match='No space'):
        _swap(ns)
    assert content(ns / 'ds') == 'old' and beside(ns) == ['ds.current', 'ds.gen-1', 'ds.sync.json']
    H.delete_dataset(ns / 'ds')                                         # a student makes room by deleting
    assert content(ns / 'ds') is None and S.listed_names(ns) == []


def test_a_second_writer_is_refused_while_the_first_one_works(ns):
    make(ns)
    fd = H.stage_lock(P.dataset_dir(ns / 'ds'))
    try:
        for path in (ns / 'ds', ns / 'ds.gen-7'):                       # whatever folder it was handed: one lock
            with pytest.raises(BlockingIOError):
                H.stage_lock(path, wait_s=0)
    finally:
        H.release_lock(fd)


def test_a_stage_works_on_the_folder_the_dataset_has_when_its_turn_comes(ns):
    """The path it was handed was resolved before another edit finished."""
    stale = make(ns)
    with NtfsLike(_held(ns)):
        _swap(ns)
        assert stale.is_dir() and P.live_dir(stale) == ns / 'ds.gen-2'
        assert E._live(stale) == (ns / 'ds.gen-2').resolve()


def test_a_remembered_state_is_never_written_for_a_generation_that_was_swapped_away(ns, monkeypatch):
    """The sidecar hashed the old folder, which a reader still holds: its record would vouch for files the dataset
    no longer has, and refuse the next upload as damaged."""
    old = make(ns)
    S.record_path(old).unlink()
    files = {rel: {'size': (old / rel).stat().st_size, 'blob_id': S.git_sha1_file(old / rel), 'lfs_sha256': None}
             for rel in FILES}
    hub = {'state': 'present', 'head': 'a' * 40, 'trees': {'data': 'x', 'meta': 'y', 'videos': 'z'}}
    real_lock = H.stage_lock

    def swapped_meanwhile(root, wait_s=None):
        monkeypatch.setattr(H, 'stage_lock', real_lock)
        with NtfsLike([old / f for f in FILES]):
            build = swap_steps.build(ns / 'ds', 'new')
            H.swap_in(build, old, None, '.tmp_edit', '.bak_edit')
        return real_lock(root, wait_s)
    monkeypatch.setattr(H, 'stage_lock', swapped_meanwhile)
    assert H.remember_identical(old, 'lena-schmidt/ds', hub, files) == 'changed'
    assert S.read_record(ns / 'ds') is None


def test_a_dataset_from_before_generations_is_adopted_and_its_folder_goes_with_the_first_edit(ns):
    swap_steps.fill(ns / 'ds', 'old')
    assert P.dataset_dir(ns / 'ds') == ns / 'ds' and S.listed_names(ns) == ['ds'] and content(ns / 'ds') == 'old'
    _swap(ns)
    assert settled(ns, 'ds', 'new'), beside(ns)


def test_a_folder_copied_in_by_hand_is_never_removed(ns):
    """A student puts a copy of the dataset's old folder back beside its generations: hidden, but kept."""
    make(ns, n=2)
    swap_steps.fill(ns / 'ds', 'from the USB stick')
    _swap(ns)
    H.recover(ns / 'ds')
    assert content(ns / 'ds') == 'new' and (ns / 'ds' / FILES[0]).read_text() == 'from the USB stick\n'


def test_the_datasets_a_start_has_work_for(ns):
    make(ns, 'fine')
    make(ns, 'recorded', pointer=False)
    make(ns, 'held', n=2)
    swap_steps.fill(ns / 'held.gen-1', 'rest')
    P.mark_path(ns / 'gone.gen-1').touch()
    (ns / 'gone.gen-1').mkdir()
    P.mark_path(ns / 'only-a-mark.gen-4').touch()
    swap_steps.fill(ns / 'plain', 'x')
    S.lock_path(ns / 'fine').touch()
    todo = H.leftover_datasets(ns)
    assert todo == {'recorded', 'held', 'gone', 'only-a-mark'}
    for name in todo:
        H.recover(ns / name)
    assert H.leftover_datasets(ns) == set() and sorted(S.listed_names(ns)) == ['fine', 'held', 'plain', 'recorded']


def test_the_new_content_is_on_the_disk_before_the_pointer_names_it(ns, monkeypatch):
    """A PC switched off at the wall right after an edit: the old folder is gone, so every file of the new one must
    have been flushed before (LevelDB syncs its files before CURRENT, Lucene before segments_N)."""
    make(ns)
    order, flush, replace = [], PC._fsync_file, os.replace
    monkeypatch.setattr(PC, '_fsync_file', lambda p: (order.append(Path(p).relative_to(ns).as_posix()), flush(p)))
    monkeypatch.setattr(os, 'replace', lambda s, d: (order.append(Path(d).name), replace(s, d)))
    _swap(ns)
    before = order[:order.index('ds.current')]
    assert {f'ds.gen-2/{f}' for f in FILES} <= set(before) and '.ds.sync.next.json' in before
    order.clear()
    rest, new = swap_steps.build(ns / 'ds', 'rest'), swap_steps.build(ns / 'part', 'part')
    E._promote_split(rest, new, {'path': swap_steps.record(ns / 'ds', 'rest'),
                                 'new': swap_steps.record(ns / 'part', 'part')}, E._default_logger())
    before = order[:order.index('.ds.journal.json')]                    # rolled forward after a crash: whole already
    assert {f'{root.name}/{f}' for root in (rest, new) for f in FILES} <= set(before)


# ── the reach: every reader of a dataset asks for its folder ──────────────────

# Where the package turns the dataset root and a name into a path (spec C, C5-05's entry points), and what each does
# with it. „folder": it asks ``dataset_dir`` or ``live_dir`` for the folder with the files.
ENTRY_POINTS = {
    ('daten/library.py', 'path_of'): 'folder',
    ('daten/library.py', 'dataset_names'): 'a namespace folder',
    ('daten/node_service.py', 'path_of'): 'folder',
    ('daten/node_service.py', '_interrupted'): 'folder',
    ('daten/node_service.py', '_busy_locked'): 'a lease key',
    ('daten/node_service.py', 'state_payload'): 'a lease key',
    ('daten/node_service.py', 'recover_all'): 'the recovery, on the dataset itself',
    ('data_processing/edit_worker.py', 'run_edit'): 'confines a path; the engine asks for the folder (_live)',
    ('data_processing/data_manager.py', '__init__'): 'the recorder',
    ('data_processing/data_manager.py', 'download_huggingface_repo'): 'unreachable from the wire (C4-02)',
    ('physical_ai_server.py', 'control_hf_server_callback'): 'folder',
    ('physical_ai_server.py', 'get_dataset_list_callback'): 'a namespace folder',
}
_JOINS = {'safe_child', 'safe_under', 'confine', 'confine_any'}
_ROOTS = {'self.root', 'save_root_path', 'ns', 'user_path', 'self.DEFAULT_SAVE_ROOT_PATH'}


def test_only_the_entry_points_turn_a_name_into_a_path():
    package, found = PARENT / 'physical_ai_server', {}
    for path in sorted(package.rglob('*.py')):
        name = path.relative_to(package).as_posix()
        if name in ('data_processing/dataset_paths.py', 'data_processing/v3_surgery.py'):
            continue                                                    # the rule itself; paths INSIDE a dataset

        def walk(node, inside):
            for child in ast.iter_child_nodes(node):
                here = child if isinstance(child, ast.FunctionDef) else inside
                called = isinstance(child, ast.Call) and ast.unparse(child.func).split('.')[-1] in _JOINS
                joined = isinstance(child, ast.BinOp) and isinstance(child.op, ast.Div) \
                    and ast.unparse(child.left) in _ROOTS
                if called or joined:
                    found.setdefault((name, here.name), here)
                walk(child, here)
        walk(ast.parse(path.read_text(encoding='utf-8')), None)
    assert set(found) == set(ENTRY_POINTS), 'a new place joins the root and a name: ask dataset_paths.dataset_dir'
    for site, what in ENTRY_POINTS.items():
        if what == 'folder':
            text = ast.unparse(found[site])
            assert 'dataset_dir(' in text or 'live_dir(' in text, site


SUITES = ('test_daten_*.py', 'test_v3_surgery_*.py')
OWN_LAYOUT = STEPS.with_name('test_daten_generations.py')               # it is in generations by itself
# What the run below may skip: the tests of the swap by two renames, whose rules test_daten_generations.py holds.
RENAMES_ONLY = {
    'test_a_kill_before_the_first_rename_keeps_the_old_copy_its_record_and_its_marker',
    'test_a_kill_between_the_renames_is_recovered_at_once', 'test_a_stage_never_takes_over_a_tmp_it_could_not_clear',
    'test_a_stalled_cleaner_never_spoils_the_recovery_of_a_killed_download', 'test_the_cleaners_lock_is_the_stage_lock'}
# What an interpreter without the package skips: importorskip's text and `needs_lerobot`'s (CI's python-tests).
NOT_INSTALLED = ('could not import', 'LeRobot only in the server image')


def test_the_daten_suites_pass_with_every_dataset_in_generations(tmp_path):
    """Acceptance 6: the whole Daten half of the server suite, its workers and its sidecar included, on datasets
    built in generations: a reader that still joins the root and the name finds no folder there. On Windows the
    suite itself runs so."""
    if PC.WINDOWS:
        return
    pytest.importorskip('av')
    pytest.importorskip('pyarrow')
    report, runs = tmp_path / 'junit.xml', tmp_path / 'runs'
    files = sorted(str(p) for pattern in SUITES for p in STEPS.parent.glob(pattern) if p != OWN_LAYOUT)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTEST_', 'EDUBOTICS_'))}
    code = f'import sys; sys.path[:0] = [{str(STEPS.parent)!r}]; import pytest; sys.exit(pytest.main(sys.argv[1:]))'
    out = subprocess.run([sys.executable, '-c', code, '-p', 'generation_mode', '-p', 'no:cacheprovider', '-q',
                          f'--junitxml={report}', f'--basetemp={runs}', *files], cwd=PARENT, env=env,
                         capture_output=True, text=True, timeout=SUITES_BOUND_S)
    assert out.returncode == 0, out.stdout[-6000:]
    cases = ElementTree.parse(report).getroot().iter('testcase')
    skipped = {c.get('name') for c in cases for s in c.iter('skipped')
               if not (s.get('message') or '').startswith(NOT_INSTALLED)}
    assert skipped == RENAMES_ONLY
    named = [p.name for p in runs.rglob('*.gen-*')]
    assert len([n for n in named if n.endswith('.gen-1')]) > 50, 'the run was not in generations'
    assert [n for n in named if n.endswith(('.sync.json', '.session.json', '.lock', '.journal.json'))] == []
