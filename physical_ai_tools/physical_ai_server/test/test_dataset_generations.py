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
* a pointer that is missing, damaged, unreadable or names nothing; a full disk; a second writer; a plain folder from
  before generations; folders copied in by hand; two spellings of one name; paths too long for Windows.
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import errno
import io
import json
import os
from pathlib import Path
import re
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
from swap_steps import fill, split, swap

PARENT = Path(__file__).resolve().parents[1]
STEPS = Path(swap_steps.__file__)
FILES = swap_steps.FILES
DIED = 9
SUITES_BOUND_S = 1200.0


@pytest.fixture(autouse=True)
def generations(monkeypatch):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.2)
    monkeypatch.setattr(PC, 'SCAN_WAIT_S', 0.2)
    with PC.patience(3600.0):                                           # every process that changes a dataset has it
        yield


@pytest.fixture()
def ns(tmp_path):
    folder = tmp_path / 'Jürgen' / 'lena-schmidt'
    folder.mkdir(parents=True)
    return folder


def make(ns, name='ds', n=1, content='old', pointer=True):
    """A dataset as an earlier edit left it: its generation, the pointer, its record."""
    dataset = ns / name
    fill(P.generation_dir(dataset, n), content)
    if pointer:
        H.point_to(dataset, n)
    S.write_record(dataset, swap_steps.record(dataset, content))
    return dataset


def later(folder, seconds):
    """Written that much later: Windows' file clock ticks every 16 ms, slower than these tests write."""
    info = folder / FILES[0]
    then = info.stat().st_mtime_ns + seconds * 10**9
    os.utime(info, ns=(then, then))


def pointer_of(dataset):
    path = P.pointer_path(dataset)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def content(dataset):
    """What a reader of the dataset finds: its content when every file is there and of
    ONE state, None when there is no dataset, else 'BROKEN'."""
    root = P.live_dir(dataset)
    if not root.is_dir():
        return None
    found = {(root / f).read_text(encoding='utf-8').strip() if (root / f).is_file() else None for f in FILES}
    return found.pop() if len(found) == 1 and None not in found else 'BROKEN'


def inside(dataset):
    return sorted(os.listdir(dataset)) if dataset.is_dir() else None


def beside(dataset):
    """The dataset's folder and its sibling files, the lock file aside."""
    return sorted(n for n in os.listdir(dataset.parent)
                  if (n == dataset.name or n.strip('.').startswith(f'{dataset.name}.')) and not n.endswith('.lock'))


def settled(dataset, want):
    """After the recovery: one generation, its pointer, its own record, nothing else."""
    if want is None:
        return beside(dataset) == []
    n = P.read_layout(dataset).live
    return (content(dataset) == want and pointer_of(dataset) == {'generation': n}
            and inside(dataset) == ['current', f'gen-{n}'] and S.read_record(dataset)['display_name'] == want
            and beside(dataset) == [dataset.name, f'{dataset.name}.sync.json'])


def run_steps(ns, what, die_at=0, held=(), layout='1'):
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(STEPS), layout, str(ns), what, str(die_at),
                          *map(str, held)], capture_output=True, text=True, encoding='utf-8', timeout=120)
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
        for unwritten in folder.rglob('.*.tmp'):                        # as on POSIX: nothing ever reads one
            unwritten.unlink()
        return n, folder
    with ThreadPoolExecutor(4) as pool:
        return [(0, whole), *pool.map(one, range(1, steps + 1))]


# ── which folder a dataset is ─────────────────────────────────────────────────

def test_without_generations_every_path_is_the_dataset_itself(monkeypatch, ns):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', False)
    fill(ns / 'ds' / 'gen-1', 'x')
    assert P.live_dir(ns / 'ds') == P.on_disk(ns / 'ds') == ns / 'ds' and type(P.lease_key(ns / 'ds')) is str
    assert P.lease_key(ns / 'DS') != P.lease_key(ns / 'ds') and not P.same_id('a/B', 'a/b')
    assert H.build_dir(ns / 'ds', '.tmp_edit') == ns / 'ds.tmp_edit' and P.is_listed(ns / 'nothing')
    assert (str(ns / 'ds' / 'gen-1' / 'meta'), ['info.json']) in list(P.walk(ns / 'ds'))


def test_a_new_dataset_is_generation_1_and_needs_no_pointer(ns):
    root = P.live_dir(ns / 'ds')
    assert root == ns / 'ds' / 'gen-1' and not root.exists()
    fill(root, 'recorded')                                              # the recorder makes it
    assert P.live_dir(ns / 'ds') == root and content(ns / 'ds') == 'recorded' and S.listed_names(ns) == ['ds']


def test_a_list_shows_every_dataset_and_every_account_and_no_leftover(ns):
    make(ns, n=3)
    fill(ns / 'ds' / 'gen-2', 'held by a reader')
    H.begin_build(H.build_dir(ns / 'ds', ''))
    fill(ns / 'plain', 'from before generations')
    make(ns, 'unreadable')
    (ns / 'half').mkdir()                                               # a first download that is running
    P.mark_path(ns / 'half', 1).touch()
    fill(ns / 'gone' / 'gen-1', 'deleted, and a program still holds it')
    P.tombstone_path(ns / 'gone', 1).touch()
    (ns / 'ds.tmp_keep').mkdir()
    (ns / 'empty').mkdir()                                              # ended before its first mark
    with NtfsLike(shut=[P.pointer_path(ns / 'unreadable')]):
        assert sorted(S.listed_names(ns)) == ['ds', 'plain', 'unreadable'], 'unreadable is not missing'
    assert S.listed_names(ns.parent) == ['lena-schmidt'], 'an account is listed as before'


@pytest.mark.parametrize('damage', [
    None, '', ' \n', '\x00' * 30, '2', '{}', '[2]', '{"generation": "2"}', '{"generation": 7}',
    '{"generation": -2}', '{"generation": true}', '{"generation": 2.0}', '{"generation": 3}', '{"gener'])
def test_a_damaged_pointer_hides_no_recording(ns, damage):
    """Missing, empty, cut short, or a number whose folder is not there or not whole: the newest whole generation."""
    fill(ns / 'ds' / 'gen-1', 'older')
    dataset = make(ns, n=2)
    P.mark_path(dataset, 3).touch()
    fill(dataset / 'gen-3', 'half')
    shutil.rmtree(dataset / 'gen-3' / 'videos')
    P.pointer_path(dataset).unlink()
    if damage is not None:
        P.pointer_path(dataset).write_text(damage, encoding='utf-8')
    assert P.live_dir(dataset) == dataset / 'gen-2' and content(dataset) == 'old'
    H.recover(dataset)
    assert pointer_of(dataset) == {'generation': 2} and content(dataset) == 'old'
    assert inside(dataset) == ['current', 'gen-1', 'gen-2'], 'what no swap recorded as replaced is not removed'


def test_the_last_content_there_is_is_never_removed_for_its_mark(ns):
    """No swap marks what the pointer names. Should it happen, the mark goes, not the recordings."""
    dataset = make(ns, n=2)
    P.mark_path(dataset, 2).touch()
    assert content(dataset) == 'old' and S.listed_names(ns) == ['ds']
    H.recover(dataset)
    assert settled(dataset, 'old')
    fill(dataset / 'gen-3', 'newer')
    P.mark_path(dataset, 2).touch()                                     # a backup, back over a later edit
    H.recover(dataset)
    assert content(dataset) == 'old', 'whoever put the pointer there meant it'
    assert inside(dataset) == ['current', 'gen-2', 'gen-3'], 'and the other one stays as well'


def test_a_full_disk_is_swept_before_the_pointer_needs_room(ns, monkeypatch):
    dataset = make(ns, pointer=False)
    P.mark_path(dataset, 2).touch()
    fill(dataset / 'gen-2', 'half')
    real = S.write_json_atomic

    def write(path, obj):
        if (dataset / 'gen-2').exists():
            raise OSError(errno.ENOSPC, 'No space left on device')
        real(path, obj)
    monkeypatch.setattr(S, 'write_json_atomic', write)
    H.recover(dataset)
    assert inside(dataset) == ['current', 'gen-1'] and content(dataset) == 'old'


def test_without_a_pointer_the_dataset_is_what_was_written_last(ns):
    """An edit's worker died before its pointer, the student recorded on, and then the pointer was damaged: the
    edit's content has the higher number."""
    dataset = make(ns)
    fill(dataset / 'gen-2', 'the edit')
    assert content(dataset) == 'old'
    fill(dataset / 'gen-1', 'old and 20 more')
    later(dataset / 'gen-1', 60)
    P.pointer_path(dataset).write_text('', encoding='utf-8')
    assert content(dataset) == 'old and 20 more'
    (dataset / 'gen-1' / FILES[0]).unlink()
    (dataset / 'gen-2' / FILES[0]).unlink()
    assert P.read_layout(dataset).live == 2, 'neither says when: the higher number'


def test_a_number_is_used_again_only_when_nothing_of_it_is_left(ns):
    dataset = make(ns, n=2)
    P.mark_path(dataset, 4).touch()
    assert H.build_dir(dataset, '') == dataset / 'gen-5'
    P.tombstone_path(dataset, 8).touch()
    assert H.build_dir(dataset, '') == dataset / 'gen-9'
    fresh = ns / 'fresh'
    fresh.mkdir()
    P.tombstone_path(fresh, 1).touch()
    fill(P.live_dir(fresh), 'recorded')                                 # a new recording under a name just deleted
    H.recover(fresh)
    assert content(fresh) == 'recorded' and inside(fresh) == ['current', 'gen-2']


def test_the_number_the_pointer_names_is_taken_even_when_its_folder_is_gone(ns):
    """Somebody removed the folder in Explorer. The next build got its number, died, and the pointer, which another
    program held, named the half-built content as the dataset."""
    dataset = ns / 'ds'
    dataset.mkdir()
    H.point_to(dataset, 2)
    assert P.live_dir(dataset) == H.build_dir(dataset, '') == dataset / 'gen-3'


def test_a_replaced_content_keeps_its_name_whatever_happens_to_the_pointer(tmp_path):
    """An edit ended between its pointer and its clean-up, and then the pointer was lost: nobody knew any more that
    the old content had been replaced. It stayed for good, and deleting the dataset brought it back into the list."""
    ends = 0
    for step, ns in every_crash(tmp_path, 'swap', lambda ns: make(ns)):
        dataset = ns / 'ds'
        if P.read_layout(dataset).live == 2:
            ends += 1
            P.pointer_path(dataset).unlink()
            H.recover(dataset)
            assert settled(dataset, 'new'), step
            H.delete_dataset(dataset)
            assert content(dataset) is None and S.listed_names(ns) == [], step
    assert ends > 5


def test_a_replaced_content_nobody_could_mark_stays_known(ns, monkeypatch):
    """A full disk, and every file of it held: no mark can be made, and nothing of it can go. Only the swap's note
    says that it was replaced, so the note stays until that is said elsewhere."""
    dataset = make(ns)
    new = swap_steps.build(dataset, 'new')
    touch = Path.touch

    def full(path, *a, **k):
        if path == P.mark_path(dataset, 1):
            raise OSError(errno.ENOSPC, 'No space left on device', str(path))
        return touch(path, *a, **k)
    monkeypatch.setattr(Path, 'touch', full)
    with NtfsLike([dataset / 'gen-1' / f for f in FILES]):
        H.swap_in(new, dataset, swap_steps.record(dataset, 'new'), '', '')
        assert content(dataset) == 'new' and S.read_record(dataset)['display_name'] == 'new'
        assert S.pending_record(dataset)['replaced'][0] == 1
    monkeypatch.setattr(Path, 'touch', touch)
    P.pointer_path(dataset).unlink()
    H.recover(dataset)
    assert settled(dataset, 'new')


def test_a_build_in_the_place_of_a_deleted_dataset_brings_nothing_back(ns):
    """Its files were still held. The pointer the build wrote named them, and the list showed the dataset again."""
    dataset = make(ns, pointer=False, n=0)
    with NtfsLike([dataset / f for f in FILES]):
        H.delete_dataset(dataset)
        assert S.listed_names(ns) == [] and P.read_layout(dataset).folders == {0}
        new = swap_steps.build(dataset, 'half')
        assert S.listed_names(ns) == [] and content(dataset) is None
        H.swap_in(new, dataset, swap_steps.record(dataset, 'half'), '', '')
        assert S.listed_names(ns) == ['ds'] and content(dataset) == 'half'


@pytest.mark.parametrize('what, held', [
    ('edited', ['the old']), ('edited', ['the old', 'the record']), ('edited', ['the record']), ('deleted', ['the old'])])
def test_a_backup_laid_over_the_dataset_is_the_dataset(ns, tmp_path, what, held):
    """A scanner held the old content, so its removal waits, with its mark or its tombstone beside it. The student
    copies the backup of the folder back: the content under that number was taken for the old one, and went."""
    dataset = make(ns)
    shutil.copytree(dataset, tmp_path / 'backup')
    files = {'the old': dataset / 'gen-1' / FILES[2], 'the record': S.record_path(dataset)}
    with NtfsLike([files[one] for one in held]):
        if what == 'deleted':
            H.delete_dataset(dataset)
        else:
            swap(dataset, 'edited')
    assert content(dataset) == (None if what == 'deleted' else 'edited')
    assert S.record_next_path(dataset).exists() == ('the record' in held)
    left = P.read_layout(dataset)
    assert (1 in left.folders & (left.marked | left.deleted)) == ('the old' in held)
    shutil.copytree(tmp_path / 'backup', dataset, dirs_exist_ok=True)
    assert content(dataset) == 'old' and S.listed_names(ns) == ['ds']
    H.recover(dataset)
    assert content(dataset) == 'old' and pointer_of(dataset) == {'generation': 1}
    assert inside(dataset) == ['current', 'gen-1', *([] if what == 'deleted' else ['gen-2'])], 'and nothing of today goes'


@pytest.mark.parametrize('sign', [P.mark_path, P.tombstone_path])
def test_a_pointer_alone_brings_no_half_removed_content_back(ns, sign):
    """Only its file came back, by a sync program: the whole content beside it stays the dataset."""
    dataset = make(ns, n=2, content='edited')
    fill(P.generation_dir(dataset, 1), 'old')
    shutil.rmtree(P.generation_dir(dataset, 1) / 'data')
    sign(dataset, 1).touch()
    H.point_to(dataset, 1)
    assert content(dataset) == 'edited'
    H.recover(dataset)
    assert (content(dataset), inside(dataset)) == ('edited', ['current', 'gen-2'])


def test_a_whole_copy_beside_an_incomplete_content_is_the_dataset(ns):
    dataset = make(ns)
    fill(P.generation_dir(dataset, 5), 'from the other PC')
    H.drop_content(dataset)
    assert content(dataset) == 'from the other PC'
    assert (inside(dataset), beside(dataset)) == (['current', 'gen-5'], ['ds'])


def test_a_link_is_no_generation(ns, tmp_path):
    outside = tmp_path / 'outside'
    fill(outside, 'foreign')
    (ns / 'ds').mkdir()
    (ns / 'ds' / 'gen-1').symlink_to(outside, target_is_directory=True)
    P.pointer_path(ns / 'ds').write_text('{"generation": 1}', encoding='utf-8')
    assert not P.live_dir(ns / 'ds').exists()


def test_a_list_asks_the_names_and_never_a_file(ns, monkeypatch):
    """/training/get_dataset_list waited 5 s for every pointer it could not read, in the group of /task/command: a
    moving arm got its stop that much later."""
    for name in 'abc':
        make(ns, name)
    make(ns, 'gone')
    with NtfsLike([ns / 'gone' / 'gen-1' / FILES[2]]):
        H.delete_dataset(ns / 'gone')
    opened, real = [], io.open
    monkeypatch.setattr(io, 'open', lambda p, *a, **k: opened.append(p) or real(p, *a, **k))
    monkeypatch.setattr(PC, 'time', types.SimpleNamespace(
        monotonic=PC.time.monotonic, sleep=lambda s: pytest.fail('a list waited')))
    with NtfsLike(shut=[P.pointer_path(ns / n) for n in 'abc'] + [P.tombstone_path(ns / 'gone', 1)]) as disk:
        with PC.patience(60.0):
            assert sorted(S.listed_names(ns)) == ['a', 'b', 'c']
    assert disk.refused == opened == [] and inside(ns / 'gone') == ['gen-1', 'gen-1.deleted', 'gen-1.incomplete']


@pytest.mark.parametrize('state,listed', [
    ({'gen-1': 0}, True), ({'gen-2': 0, 'current': 2}, True), ({'data': 0, 'meta': 0}, True), ({}, False),
    ({'gen-1': 0, 'gen-1.incomplete': 0}, False), ({'gen-1': 0, 'gen-1.deleted': 0}, False),
    ({'gen-1': 0, 'gen-1.incomplete': 0, 'current': 1}, True), ({'gen-1.deleted': 0}, False), ({'current': 1}, False),
    ({'gen-1': 0, 'gen-1.deleted': 0, 'gen-2': 0}, True), ({'notes.txt': 0}, True)], ids=lambda v: str(v)[:60])
def test_what_a_list_shows_follows_from_the_names(ns, state, listed):
    """The same answer as the pointer's own, for every folder a delete, a first download or a crash leaves."""
    dataset = ns / 'ds'
    dataset.mkdir()
    for name, number in state.items():
        if '.' in name:
            (dataset / name).touch()
        elif name == 'current':
            H.point_to(dataset, number)
        else:
            fill(dataset / name if name.startswith('gen') else dataset, name)
    assert P.is_listed(dataset) is listed
    assert listed is (P.read_layout(dataset).live is not None or 'notes.txt' in state)


# ── unreadable is not missing ─────────────────────────────────────────────────

@pytest.mark.parametrize('what', ['the pointer', 'the note'])
def test_a_file_that_cannot_be_read_stops_the_stage_and_nothing_is_removed(ns, what):
    """20 episodes recorded after an edit were gone at the next start: the pointer could not be read, so the folder
    it named counted as rest."""
    dataset = make(ns, n=3, content='edited, then 20 more recorded')
    fill(dataset / 'gen-2', 'before the edit')
    P.mark_path(dataset, 2).touch()
    P.mark_path(dataset, 3).touch()                                     # and were it marked too
    S.write_json_atomic(S.record_next_path(dataset), {'record': None, 'generation': 9, 'marker': None})
    shut = {'the pointer': P.pointer_path(dataset), 'the note': S.record_next_path(dataset)}[what]
    P.mark_path(dataset, 3).unlink()
    before = inside(dataset), beside(dataset)
    with NtfsLike(shut=[shut]):
        for stage in (lambda: H.recover(dataset), lambda: swap(dataset, 'x'), lambda: H.settle(dataset)):
            with pytest.raises(PermissionError) as refused:
                stage()
            assert PC.is_busy(refused.value) and (inside(dataset), beside(dataset)) == before
    H.recover(dataset)
    assert content(dataset) == 'edited, then 20 more recorded' and 'gen-2' not in inside(dataset)


def test_a_folder_that_cannot_be_listed_is_not_an_empty_one(ns, monkeypatch):
    dataset, real = make(ns), os.scandir

    def scandir(path='.'):
        if Path(path) == dataset:
            raise refusal(5, path)
        return real(path)
    monkeypatch.setattr(os, 'scandir', scandir)
    with pytest.raises(PermissionError):
        P.live_dir(dataset)
    assert P.is_listed(dataset)


def test_a_pointer_held_the_moment_it_was_written_never_undoes_the_edit(ns, monkeypatch):
    """A scanner opens the new pointer at once and shares it with nobody. The edit was reported as done while its
    new folder was deleted."""
    dataset, real = make(ns), os.replace

    def replace(src, dst, **k):
        real(src, dst, **k)
        if Path(dst) == P.pointer_path(dataset):
            scanner.shut.add(os.path.realpath(dst))
            scanner.held.add(os.path.realpath(dst))
    monkeypatch.setattr(os, 'replace', replace)
    with NtfsLike() as scanner:
        swap(dataset, 'new')
    assert content(dataset) == 'new' and inside(dataset) == ['current', 'gen-1', 'gen-2']
    H.recover(dataset)
    assert settled(dataset, 'new')


def test_a_record_that_cannot_be_read_is_never_replaced_by_an_empty_one(ns):
    dataset = make(ns)
    S.update_record(dataset, 'lena-schmidt/ds', hub_sha='a' * 40)
    for holder in ({'shut': [S.record_path(dataset)]}, {'held': [S.record_path(dataset)]}):
        with NtfsLike(**holder), pytest.raises(PermissionError):
            S.update_record(dataset, 'lena-schmidt/ds', private=True)
        assert S.read_record(dataset)['hub_sha'] == 'a' * 40 and not list(ns.glob('.*.tmp'))


# ── names ─────────────────────────────────────────────────────────────────────

def test_a_dataset_may_have_any_name_the_layout_uses(ns):
    """Hugging Face knows such names, and a student may type one."""
    for name in ('gen-3', 'current', 'gen-1.incomplete', 'omx_f_x.gen-2', 'omx_f_x.current'):
        dataset = make(ns, name)
        swap(dataset, 'new')
        assert settled(dataset, 'new'), name
    assert sorted(S.listed_names(ns)) == ['current', 'gen-1.incomplete', 'gen-3', 'omx_f_x.current', 'omx_f_x.gen-2']


def test_a_name_too_long_for_windows_is_refused_before_anything_is_recorded(monkeypatch, tmp_path):
    ns = tmp_path / 'u'
    ns.mkdir()
    monkeypatch.setattr(PC, 'MAX_PATH_CHARS', 240)
    longest = 'n' * (240 - len(str(ns / 'x' / 'gen-1' / P._LONGEST_FILE)) + 1)
    assert len(str(P.live_dir(ns / longest) / P._LONGEST_FILE)) == 240
    with pytest.raises(P.DatasetPathError, match='zu lang'):
        P.live_dir(ns / (longest + 'n'))
    fill(ns / (longest + 'n') / 'gen-1', 'there already')
    assert P.live_dir(ns / (longest + 'n')).is_dir(), 'a dataset that exists is never refused'


def test_the_limit_covers_every_path_a_stage_makes_in_a_generation(monkeypatch):
    """The limit is counted on the longest video; what is longer fits below MAX_PATH's 259 or is not opened by us:
    the hub client gives its own deep files the extended path, and so does our removal of them."""
    longer = [os.path.join('images', 'observation.images.gripper', 'episode-000000', 'frame-000000.png')]
    assert max(map(len, longer)) - len(P._LONGEST_FILE) <= 259 - 240
    monkeypatch.setattr(PC, 'WINDOWS', True)
    removed = []
    monkeypatch.setattr(shutil, 'rmtree', lambda path, ignore_errors: removed.append((path, ignore_errors)))
    PC.remove_tree('/u/gen-1/.cache')
    assert removed == [('\\\\?\\' + os.path.abspath('/u/gen-1/.cache'), True)]


def test_no_folder_of_a_dataset_is_a_device_name(monkeypatch, ns):
    """S9: `NUL`, `CON` … are devices on Windows, with any ending; nothing the layout adds is one."""
    for n in (0, 1, 12):
        for path in (P.generation_dir(ns / 'ds', n or 1), P.pointer_path(ns), P.mark_path(ns, n),
                     P.tombstone_path(ns, n)):
            assert not P.is_windows_device_name(path.name)
    monkeypatch.setattr(P, '_judges_device_names', lambda: True)
    with pytest.raises(P.DatasetPathError):
        P.safe_child(ns, 'con')


def _ignores_case(folder):
    (folder / 'Case').mkdir()
    return (folder / 'case').exists()


def test_two_spellings_are_one_dataset_where_the_disk_says_so(tmp_path):
    """„Wuerfel" was recorded into while an edit held „wuerfel": two leases, and the edit removed the folder the
    recorder wrote to."""
    ns = tmp_path / 'Lena'
    ns.mkdir()
    big, small = make(ns, 'omx_f_Wuerfel'), ns / 'omx_f_wuerfel'
    leases = {P.lease_key(big): 'record'}
    assert leases.get(P.lease_key(small)) == 'record' and P.lease_key(small) == P.lease_key(big)
    assert P.lease_key(ns / 'omx_f_other') not in leases
    assert P.same_id('Lena/omx_f_Wuerfel', 'lena/omx_f_wuerfel') and not P.same_id('Lena/a', None)
    if _ignores_case(tmp_path):                                         # Windows, macOS
        assert P.on_disk(small) == P.on_disk(tmp_path / 'lena' / 'OMX_f_wuerfel') == big
        assert P.live_dir(small).samefile(P.live_dir(big))
        S.update_record(small, 'lena/omx_f_wuerfel', hub_sha='a' * 40)
        assert S.own_record(big, 'Lena/omx_f_Wuerfel')['display_name'] == 'old', 'one record, nothing of it lost'
        swap(P.on_disk(small), 'new')
        assert S.listed_names(ns) == ['omx_f_Wuerfel'] and content(big) == 'new'
    else:
        assert P.on_disk(small) == small and not P.live_dir(small).exists()


# ── a crash before every single step ─────────────────────────────────────────

def _held(ns):
    """Another program has the dataset's parquet and mp4 open."""
    return [ns / 'ds' / 'gen-1' / f for f in FILES[1:]]


@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_swap_that_dies_anywhere_leaves_the_old_content_or_the_new_one(tmp_path, held):
    seen = set()
    for step, ns in every_crash(tmp_path, 'swap', make, held):
        dataset = ns / 'ds'
        now = content(dataset)
        assert now in ('old', 'new'), f'step {step}: {now}'
        assert S.listed_names(ns) == ['ds'], step
        layout = P.read_layout(dataset)
        assert not (layout.pointed and layout.live in layout.marked), f'step {step}: the dataset is marked'
        assert S.read_record(dataset)['display_name'] == now, f'step {step}: the record is not the content\'s'
        H.recover(dataset)
        assert settled(dataset, now), f'step {step}: {beside(dataset)} {inside(dataset)}'
        seen.add(now)
    assert seen == {'old', 'new'}


def test_a_swap_that_died_and_lost_its_pointer_still_shows_a_whole_dataset(tmp_path):
    """Two faults at once: the crash, and then the pointer. The recordings are in one of the two folders."""
    for step, ns in every_crash(tmp_path, 'swap', make):
        P.pointer_path(ns / 'ds').write_text('', encoding='utf-8')
        now = content(ns / 'ds')
        assert now in ('old', 'new'), f'step {step}: {now}'
        H.recover(ns / 'ds')
        assert content(ns / 'ds') == now, step


def test_a_first_download_that_dies_anywhere_is_whole_or_not_there(tmp_path):
    seen = set()
    for step, ns in every_crash(tmp_path, 'new', lambda ns: None):
        now = content(ns / 'fresh')
        assert now in (None, 'new'), f'step {step}: {now}'
        assert S.listed_names(ns) == (['fresh'] if now else []), step
        H.recover(ns / 'fresh')
        assert settled(ns / 'fresh', now), f'step {step}: {beside(ns / "fresh")}'
        seen.add(now)
    assert seen == {None, 'new'}


@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_split_that_dies_anywhere_is_done_or_undone(tmp_path, held):
    """The job says „failed“, so what it began is taken back; what it finished stands."""
    ends = set()
    for step, ns in every_crash(tmp_path, 'split', make, held):
        ds, part = ns / 'ds', ns / 'part'
        now = (content(ds), content(part))
        assert now in {('old', None), ('old', 'part'), ('rest', 'part')}, f'step {step}: {now}'
        E.recover_split(ds)
        H.recover(ds)
        H.recover(part)
        end = (content(ds), content(part))
        assert end == (now if now != ('old', 'part') else ('old', None)), f'step {step}: {now} -> {end}'
        assert settled(ds, end[0]) and settled(part, end[1]), f'step {step}: {os.listdir(ns)}'
        ends.add(end)
    assert ends == {('old', None), ('rest', 'part')}


@pytest.mark.parametrize('changed', ['ds', 'part'])
def test_a_split_that_died_never_takes_a_later_recording_back(tmp_path, changed):
    """Nobody recovered the dead worker, and the student went on: into the old dataset, or into the new one."""
    between = 0
    for step, ns in every_crash(tmp_path, 'split', make):
        datasets = {'ds': ns / 'ds', 'part': ns / 'part'}
        if content(datasets[changed]) is None:
            continue
        fill(P.live_dir(datasets[changed]), '20 new episodes')
        before = {name: content(d) for name, d in datasets.items()}
        between += before in ({'ds': 'old', 'part': '20 new episodes'}, {'ds': '20 new episodes', 'part': 'part'})
        E.recover_split(datasets['ds'])
        for d in datasets.values():
            H.recover(d)
        assert {name: content(d) for name, d in datasets.items()} == before, f'step {step}'
        assert not S.journal_path(datasets['ds']).exists()
    assert between, 'no crash point between the two swaps was seen'


@pytest.mark.parametrize('pointer', [True, False], ids=['pointer', 'recorded, no pointer'])
@pytest.mark.parametrize('held', [lambda ns: (), _held], ids=['free', 'held open'])
def test_a_delete_that_dies_anywhere_leaves_the_dataset_whole_or_gone(tmp_path, held, pointer):
    def prepare(ns):
        make(ns, n=2, pointer=pointer)
        if pointer:
            fill(ns / 'ds' / 'gen-1', 'older')                          # what another program still held
            P.mark_path(ns / 'ds', 1).touch()
    ends = set()
    for step, ns in every_crash(tmp_path, 'delete', prepare, held):
        dataset = ns / 'ds'
        now = content(dataset)
        assert now in (None, 'old'), f'step {step}: {now}'
        H.recover(dataset)
        assert content(dataset) == now, f'step {step}: the recovery brought back or lost the dataset'
        H.recover(dataset)
        assert settled(dataset, now), f'step {step}: {beside(dataset)}'
        ends.add(now)
    assert ends == {None, 'old'}


def test_a_recovery_that_dies_anywhere_is_finished_by_the_next_one(tmp_path):
    """The two states a recovery has work in: after the pointer, and with a split's journal."""
    def half_swapped(ns):
        dataset = make(ns)
        fill(dataset / 'gen-2', 'new')
        S.write_json_atomic(S.record_next_path(dataset), {
            'record': swap_steps.record(dataset, 'new'), 'generation': 2, 'marker': None,
            'replaced': [1, H._folder_number(dataset, 1)]})
        H.point_to(dataset, 2)

    def journaled(ns):
        ds, part = make(ns), make(ns, 'part', content='part')
        S.write_json_atomic(S.journal_path(ds), {
            'op': 'split', 'path': str(ds), 'new': str(part), 'was': S.meta_digest(P.live_dir(ds)),
            'part': S.meta_digest(P.live_dir(part))})
    for prepare, want in ((half_swapped, {'ds': 'new', 'part': None}), (journaled, {'ds': 'old', 'part': None})):
        for step, ns in every_crash(tmp_path / prepare.__name__, 'recover', prepare):
            assert content(ns / 'ds') == want['ds'], step
            E.recover_split(ns / 'ds')
            for name in ('ds', 'part'):
                H.recover(ns / name)
                assert settled(ns / name, want[name]), f'step {step}: {os.listdir(ns)}'


def test_the_two_renames_lose_the_name_where_the_pointer_does_not(tmp_path):
    """Why Windows does not get today's swap. The real ``swap_in`` with the seam off: a crash between its two
    renames leaves no dataset of that name until the next start, and with a file of it held open NTFS refuses the
    first rename, so no edit ever lands. With the pointer neither happens (the tests above, the same steps)."""
    def prepare(ns):
        fill(ns / 'ds', 'old')
    lost = [step for step, ns in every_crash(tmp_path, 'swap', prepare, layout='0') if not (ns / 'ds').is_dir()]
    assert lost, 'today there is a moment without the dataset'
    held = tmp_path / 'held' / 'lena-schmidt'
    held.mkdir(parents=True)
    prepare(held)
    refused = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(STEPS), '0', str(held), 'swap', '0',
                              str(held / 'ds' / FILES[2])], capture_output=True, text=True, encoding='utf-8',
                             timeout=120)
    assert refused.returncode == 1 and 'refused like NTFS' in refused.stderr
    assert (held / 'ds' / FILES[0]).read_text(encoding='utf-8') == 'old\n'


# ── another program, a second writer, a full disk ─────────────────────────────

def test_a_reader_keeps_its_generation_and_it_goes_once_nobody_holds_it(ns):
    dataset = make(ns)
    old = dataset / 'gen-1' / FILES[1]
    with NtfsLike(_held(ns)) as disk:
        with open(old, encoding='utf-8') as reader:
            swap(dataset, 'new')
            assert content(dataset) == 'new' and reader.read() == 'old\n'
        assert disk.refused and old.is_file(), 'the held files stay'
        for n in range(3):                                              # and edits go on beside it
            swap(dataset, f'new{n}')
        assert content(dataset) == 'new2' and S.listed_names(ns) == ['ds']
    H.recover(dataset)
    assert settled(dataset, 'new2')


@pytest.mark.parametrize('mode', ['held', 'shut'])
def test_a_scanner_that_reads_a_new_file_for_a_moment_stops_nothing(ns, monkeypatch, mode):
    """Every file the swap makes, the fresh mp4 and the pointer among them, is taken the moment it is there, for
    0.3 s: longer than a small file's wait here, shorter than a scan's."""
    monkeypatch.setattr(PC, 'SCAN_WAIT_S', 5.0)
    dataset = make(ns)
    build = swap_steps.build(dataset, 'new')
    with NtfsLike(**{mode: [build / f for f in FILES]}, for_s=0.3) as scanner:
        H.swap_in(build, dataset, swap_steps.record(dataset, 'new'), '', '')
        assert {Path(path).name for _, path in scanner.refused} & {Path(f).name for f in FILES}
    assert settled(dataset, 'new')


def test_a_pointer_another_program_holds_fails_the_swap_and_changes_nothing(ns):
    dataset = make(ns)
    before = inside(dataset), beside(dataset)
    for holder in ({'held': [P.pointer_path(dataset)]}, {'shut': [P.pointer_path(dataset)]}):
        with NtfsLike(**holder):
            for action in (lambda: swap(dataset, 'new'), lambda: H.delete_dataset(dataset)):
                with pytest.raises(PermissionError) as refused:
                    action()
                assert PC.is_busy(refused.value) and beside(dataset) == before[1] and not list(ns.rglob('*.tmp'))
        H.recover(dataset)
        assert (inside(dataset), beside(dataset)) == before and settled(dataset, 'old')


def test_a_delete_after_a_dead_edit_brings_nothing_back(tmp_path):
    """The edit's worker died, and the student deletes at once: the edit's content must not appear as the dataset."""
    for step, ns in every_crash(tmp_path, 'swap', make):
        H.delete_dataset(ns / 'ds')
        assert settled(ns / 'ds', None), f'step {step}: {beside(ns / "ds")} {inside(ns / "ds")}'


def test_a_refused_delete_leaves_what_it_found(ns):
    """It took the mark of a half-built folder with it, which then was the newest whole one."""
    dataset = make(ns)
    P.mark_path(dataset, 2).touch()
    fill(dataset / 'gen-2', 'half built')
    before = inside(dataset)
    with NtfsLike([P.pointer_path(dataset)]), pytest.raises(PermissionError):
        H.delete_dataset(dataset)
    assert inside(dataset) == before
    P.pointer_path(dataset).unlink()
    assert content(dataset) == 'old'


def test_a_split_that_cannot_move_the_old_pointer_takes_the_new_dataset_back(ns):
    dataset = make(ns)
    with NtfsLike([P.pointer_path(dataset)]):
        with pytest.raises(E.DataEditError, match='anderen Programm benutzt'):
            split(dataset, ns / 'part')
    assert settled(dataset, 'old') and settled(ns / 'part', None)
    assert E.recover_split(dataset) is None


def test_a_split_that_fails_at_its_first_half_leaves_nothing(ns, monkeypatch):
    dataset, real = make(ns), S.write_json_atomic

    def full(path, obj):
        if Path(path) == S.record_next_path(ns / 'part'):
            raise OSError(errno.ENOSPC, 'No space left on device')
        real(path, obj)
    monkeypatch.setattr(S, 'write_json_atomic', full)
    with pytest.raises(E.DataEditError, match='wiederhergestellt'):
        split(dataset, ns / 'part')
    assert settled(dataset, 'old') and settled(ns / 'part', None), 'both builds are gone at once'


def test_a_split_that_cannot_take_the_new_dataset_back_says_so_to_the_next_recovery(ns, monkeypatch):
    """Both pointers are held: the old one refuses the split, the new one its own removal. The journal stays until
    the new dataset is gone, and the old one was never touched."""
    dataset, part = make(ns), ns / 'part'
    real = os.replace

    def replace(src, dst, **k):
        real(src, dst, **k)
        if Path(dst) == P.pointer_path(part):
            program.held.add(os.path.realpath(dst))
    monkeypatch.setattr(os, 'replace', replace)
    with NtfsLike([P.pointer_path(dataset)]) as program, pytest.raises(E.DataEditError):
        split(dataset, part)
    assert (content(dataset), content(part)) == ('old', 'part') and S.journal_path(dataset).exists()
    assert E.recover_split(dataset) == 'back'
    H.recover(dataset)
    assert settled(dataset, 'old') and settled(part, None)


def test_each_half_of_a_split_keeps_its_own_record(ns):
    """The old dataset's record was held, and the new one edited before the next start: the old one kept the record
    from before the split, and its upload was refused as damaged."""
    dataset, part = make(ns), ns / 'part'
    with NtfsLike([S.record_path(dataset)]):
        split(dataset, part)
        assert S.read_record(dataset)['display_name'] == 'rest', 'read before it is promoted'
        swap(part, 'part2')
    assert (content(dataset), content(part)) == ('rest', 'part2') and settled(part, 'part2')
    S.update_record(dataset, 'lena-schmidt/ds', hub_sha='a' * 40)       # an upload, before any other stage
    record = S.read_record(dataset)
    assert (record['display_name'], record['hub_sha']) == ('rest', 'a' * 40)
    H.recover(dataset)
    assert settled(dataset, 'rest') and S.read_record(dataset) == record


def test_a_build_never_starts_before_the_pointer_names_todays_content(ns):
    """A recorded dataset has no pointer yet. Were its first edit's mark lost (a cleaning tool), the half-built folder
    would be the newest one without a mark."""
    dataset = make(ns, pointer=False)
    swap_steps.build(dataset, 'half')
    P.mark_path(dataset, 2).unlink()
    assert pointer_of(dataset)['generation'] == 1 and content(dataset) == 'old'


def test_only_a_generation_of_the_dataset_is_ever_pointed_at(ns):
    dataset = make(ns)
    fill(ns / 'ds.tmp_edit', 'new')
    fill(ns / 'other' / 'gen-2', 'new')
    for build in (ns / 'ds.tmp_edit', ns / 'other' / 'gen-2', dataset):
        with pytest.raises(ValueError):
            H.swap_in(build, dataset, None, '.tmp_edit', '.bak_edit')
    assert content(dataset) == 'old' and pointer_of(dataset) == {'generation': 1}


def test_a_content_that_fails_its_check_is_never_pointed_at(ns):
    dataset = make(ns)

    def check(folder):
        assert folder == dataset / 'gen-2' and P.mark_path(dataset, 2).exists(), 'checked while it is still a build'
        raise RuntimeError('not what was verified')
    with pytest.raises(RuntimeError):
        swap(dataset, 'new', check=check)
    assert settled(dataset, 'old')


@pytest.mark.parametrize('stamp', ['_scene_provenance', '_record_rule'])
def test_a_stamp_another_program_holds_is_written_again(ns, monkeypatch, stamp):
    """The scanner opens the temporary file the moment it was written; without a second try the edit failed."""
    dataset = make(ns)
    tries, load = [], E._load_sibling

    class Engine:
        SurgeryError = E.DataEditError
        assemble = staticmethod(lambda out, parts, repo_id, progress: fill(out, 'new'))
        verify_or_raise = staticmethod(lambda out, parts: None)

    def held_twice(sources, out):
        tries.append(sources)
        if len(tries) < 3:
            raise refusal(32, out / 'meta' / 'stamp.json')
    monkeypatch.setattr(E, '_load_sibling',
                        lambda package, name: Engine if name == 'v3_surgery' else load(package, name))
    monkeypatch.setattr(E, stamp, lambda: types.SimpleNamespace(copy_stamp=held_twice))
    E._build(H.build_dir(dataset, ''), [(types.SimpleNamespace(root=P.live_dir(dataset)), 0)], 'lena-schmidt/ds', None,
             E._default_logger())
    assert len(tries) == 3


def test_a_held_record_never_keeps_the_replaced_content_whole(ns):
    """The clean-up stopped at the record, so the content an edit had replaced stayed whole beside the new one. With the
    pointer damaged after it nobody knew that any more, and a delete of the dataset showed the old content."""
    dataset = make(ns)
    with NtfsLike([S.record_path(dataset)]):
        swap(dataset, 'edited')
        assert inside(dataset) == ['current', 'gen-2'], 'what was replaced is gone'
        with pytest.raises(PermissionError):
            H.settle(dataset)                                           # and the record is still owed
    P.pointer_path(dataset).write_text('', encoding='utf-8')
    H.delete_dataset(dataset)
    assert content(dataset) is None


def test_nobody_waits_for_what_can_wait(ns, monkeypatch):
    """Three old marks another program holds cost an edit 30 s."""
    dataset = make(ns)
    marks = [P.mark_path(dataset, n) for n in (4, 5, 6)]
    for mark in marks:
        mark.touch()
    monkeypatch.setattr(PC, 'time', types.SimpleNamespace(
        monotonic=PC.time.monotonic, sleep=lambda s: pytest.fail('waited for a file that can wait')))
    with NtfsLike([*marks, S.record_path(dataset)]):
        H.settle(dataset)
        H.delete_dataset(dataset)
    assert content(dataset) is None


def test_half_of_a_folder_never_passes_for_a_whole_one(ns):
    """What is removed is marked first: a program holds one file of it, and then the pointer is lost."""
    dataset = make(ns)
    build = swap_steps.build(dataset, 'half')
    with NtfsLike([build / FILES[2]]):
        H.discard(build)
    assert build.is_dir() and P.mark_path(dataset, 2).exists()
    with NtfsLike([dataset / 'gen-1' / FILES[2]]):
        swap(dataset, 'new')
    assert P.mark_path(dataset, 1).exists() and (dataset / 'gen-1').is_dir()
    P.pointer_path(dataset).write_text('', encoding='utf-8')
    assert content(dataset) == 'new'
    H.recover(dataset)
    H.recover(dataset)
    assert settled(dataset, 'new')


def test_the_crash_marker_goes_only_with_the_content_it_warns_about(ns):
    dataset = make(ns)
    marker = S.session_marker_path(dataset)
    marker.write_text('{}', encoding='utf-8')
    H.discard(swap_steps.build(dataset, 'half'))
    H.recover(dataset)
    assert marker.exists()
    with NtfsLike([S.record_path(dataset)]):                            # the edit's record waits for the next stage
        swap(dataset, 'new')
        assert not marker.exists() and S.record_next_path(dataset).exists()
        marker.write_text('{"a later session": true}', encoding='utf-8')
        os.utime(marker, ns=(1, 1))
    H.recover(dataset)
    assert marker.exists(), 'the later session\'s marker warns about the content there is now'
    marker.unlink()
    assert settled(dataset, 'new')


def test_the_recovery_removes_the_copies_a_keep_both_left(ns):
    dataset = make(ns)
    copies = [H.tmp_path_of(dataset, mode) for mode in ('keep', 'base')]
    assert [c.name for c in copies] == ['ds.tmp_keep', 'ds.tmp_base']
    for copy in copies:
        fill(copy, 'copy')
    H.recover(dataset)
    assert settled(dataset, 'old')


def test_a_failure_after_the_pointer_never_removes_the_dataset(ns, monkeypatch):
    dataset = make(ns)
    build = swap_steps.build(dataset, 'new')
    monkeypatch.setattr(S, 'promote_record', lambda *a: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'disk full')))
    H.swap_in(build, dataset, swap_steps.record(dataset, 'new'), '', '')
    assert content(dataset) == 'new', 'the new content stands'
    H.discard(P.live_dir(dataset))                                      # what a failing download calls on its build
    assert content(dataset) == 'new'
    monkeypatch.undo()
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    H.recover(dataset)
    assert settled(dataset, 'new'), 'the next stage or start promotes the record'


@pytest.mark.parametrize('first', [False, True], ids=['an edit', 'a first download'])
@pytest.mark.parametrize('failing', ['pointer', 'note', 'mark'])
def test_a_full_disk_leaves_the_old_content(ns, monkeypatch, failing, first):
    dataset = ns / 'ds' if first else make(ns)
    full = OSError(errno.ENOSPC, 'No space left on device')
    real_write, real_touch = S.write_json_atomic, Path.touch
    names = {'pointer': 'current', 'note': '.ds.sync.next.json'}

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
    if first and failing == 'pointer':                                  # whole, on the disk, and nothing before it
        swap(dataset, 'new')
        assert content(dataset) == 'new' and P.read_layout(dataset).pointed is False
    else:
        with pytest.raises(OSError, match='No space'):
            swap(dataset, 'new')
        assert content(dataset) == (None if first else 'old')
        assert inside(dataset) in ((None, []) if first else (['current', 'gen-1'],))
    H.delete_dataset(dataset)                                           # a student makes room by deleting
    assert content(dataset) is None and not any(P.read_layout(d).live for d in ns.iterdir() if d.is_dir())


@pytest.mark.parametrize('pointer', [True, False], ids=['pointer', 'recorded, no pointer'])
def test_a_delete_on_a_full_disk_with_a_held_file_deletes(ns, monkeypatch, pointer):
    """It said „done“ and the half dataset stayed in the list. The tombstone is a rename and needs no space."""
    dataset = make(ns, pointer=pointer)
    real = os.open

    def full(path, flags, *a, **k):
        if flags & os.O_CREAT and not os.path.exists(path):
            raise OSError(errno.ENOSPC, 'No space left on device', str(path))
        return real(path, flags, *a, **k)
    monkeypatch.setattr(os, 'open', full)
    monkeypatch.setattr(S, 'write_json_atomic', lambda *a: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'full')))
    with NtfsLike(_held(ns)):
        H.delete_dataset(dataset)
        assert S.listed_names(ns) == [] and content(dataset) is None
        assert (dataset / 'gen-1' / FILES[2]).exists(), 'the held file is still there'
    monkeypatch.undo()
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    assert H.leftover_datasets(ns) == {'ds'}
    H.recover(dataset)
    assert settled(dataset, None)


def test_a_new_recording_under_a_deleted_name_starts_with_an_empty_record(ns):
    """The deleted dataset's record was held; it must not speak for the next one of that name."""
    dataset = make(ns)
    with NtfsLike([S.record_path(dataset)]):
        H.delete_dataset(dataset)
    assert S.record_path(dataset).exists() and H.leftover_datasets(ns) == {'ds'}
    H.recover(dataset)
    assert settled(dataset, None)


def test_a_second_writer_is_refused_while_the_first_one_works(ns):
    dataset = make(ns)
    fd = H.stage_lock(dataset)
    try:
        with pytest.raises(BlockingIOError):
            H.stage_lock(dataset, wait_s=0)
    finally:
        H.release_lock(fd)
    H.release_lock(H.stage_lock(dataset, wait_s=0))
    with NtfsLike([S.lock_path(dataset)]), pytest.raises(BlockingIOError):
        H.stage_lock(dataset, wait_s=0)                                 # removed, and somebody still has it open


def test_a_remembered_state_is_never_written_for_a_generation_that_was_swapped_away(ns, monkeypatch):
    """The sidecar hashed the old folder, which a reader still holds: its record would vouch for files the dataset
    no longer has, and refuse the next upload as damaged."""
    dataset = make(ns)
    S.record_path(dataset).unlink()
    old = P.live_dir(dataset)
    files = {rel: {'size': (old / rel).stat().st_size, 'blob_id': S.git_sha1_file(old / rel), 'lfs_sha256': None}
             for rel in FILES}
    hub = {'state': 'present', 'head': 'a' * 40, 'trees': {'data': 'x', 'meta': 'y', 'videos': 'z'}}
    real_lock = H.stage_lock

    def swapped_meanwhile(root, wait_s=None):
        monkeypatch.setattr(H, 'stage_lock', real_lock)
        with NtfsLike([old / f for f in FILES]):
            H.swap_in(swap_steps.build(dataset, 'new'), dataset, None, '.tmp_edit', '.bak_edit')
        return real_lock(root, wait_s)
    monkeypatch.setattr(H, 'stage_lock', swapped_meanwhile)
    assert H.remember_identical(dataset, 'lena-schmidt/ds', hub, files) == 'changed'
    assert S.read_record(dataset) is None


def test_a_lock_that_cannot_be_released_is_closed_all_the_same(ns, monkeypatch):
    """Its descriptor stayed open, and with it the lock, for as long as the process lived."""
    closed, close = [], os.close
    fd = H.stage_lock(ns / 'ds')
    monkeypatch.setattr(H, 'fcntl', None)
    monkeypatch.setattr(PC, 'unlock_file', lambda fd: (_ for _ in ()).throw(OSError(errno.EIO, 'the drive is gone')))
    monkeypatch.setattr(os, 'close', lambda n: closed.append(n) or close(n))
    H.release_lock(fd)
    assert closed == [fd]


# ── a plain dataset, and what a hand put there ────────────────────────────────

@pytest.mark.parametrize('action', ['swap', 'split', 'delete'])
def test_a_plain_dataset_goes_with_the_action_that_replaced_it(ns, action):
    dataset = ns / 'ds'
    fill(dataset, 'old')
    (dataset / 'images' / 'cam').mkdir(parents=True)
    (dataset / 'notizen.txt').write_text('mine', encoding='utf-8')
    assert P.live_dir(dataset) == dataset and S.listed_names(ns) == ['ds'] and content(dataset) == 'old'
    if action == 'delete':
        H.delete_dataset(dataset)
        assert inside(dataset) == ['notizen.txt'] and content(dataset) is None
        return
    swap(dataset, 'rest') if action == 'swap' else split(dataset, ns / 'part')
    assert inside(dataset) == ['current', 'gen-1', 'notizen.txt'] and content(dataset) == 'rest'


def test_a_refused_edit_leaves_a_plain_dataset_as_it_was(ns, monkeypatch):
    """Nothing beside its content before, nothing after; and a failure really is one, although the new content is
    whole and was written last."""
    dataset = ns / 'ds'
    fill(dataset, 'old')
    H.discard(swap_steps.build(dataset, 'half'))
    assert inside(dataset) == ['data', 'meta', 'videos'] and content(dataset) == 'old'
    build, real = swap_steps.build(dataset, 'new'), S.write_json_atomic

    def full(path, obj):
        if Path(path) == P.pointer_path(dataset):
            raise OSError(errno.ENOSPC, 'No space left on device')
        real(path, obj)
    monkeypatch.setattr(S, 'write_json_atomic', full)
    with pytest.raises(OSError):
        H.swap_in(build, dataset, None, '', '')
    assert inside(dataset) == ['data', 'meta', 'videos'] and content(dataset) == 'old'


def test_a_pointer_never_finished_is_removed(ns):
    """A process that ended while it wrote one: it kept the folder of a deleted dataset in the list."""
    dataset = make(ns)
    (dataset / '.current.4711.tmp').write_text('{"gen', encoding='utf-8')
    assert H.leftover_datasets(ns) == {'ds'}
    H.recover(dataset)
    assert settled(dataset, 'old')
    (dataset / '.current.4712.tmp').write_text('{"gen', encoding='utf-8')
    H.delete_dataset(dataset)
    assert settled(dataset, None)


def test_a_plain_dataset_does_not_count_its_neighbours(ns):
    dataset = ns / 'ds'
    fill(dataset, 'old')
    alone = [folder for folder, _ in P.walk(dataset)]
    swap_steps.build(dataset, 'new')
    assert [folder for folder, _ in P.walk(P.live_dir(dataset))] == alone


def test_a_folder_copied_in_by_hand_is_never_removed(ns):
    """From another PC, above and below the dataset's own number, and a plain copy: hidden, but kept. A swap removes
    only the folder it noted as replaced, never another one under its number."""
    dataset = make(ns, n=2)
    fill(dataset / 'gen-1', 'copied in, older')
    fill(dataset / 'gen-7', 'copied in, newer')
    fill(dataset, 'from the USB stick')
    swap(dataset, 'new')
    assert content(dataset) == 'new' and pointer_of(dataset) == {'generation': 8}
    fill(dataset / 'gen-2', 'copied in under the replaced number')
    later(dataset / 'gen-2', 60)
    H.recover(dataset)
    assert inside(dataset) == ['current', 'data', 'gen-1', 'gen-2', 'gen-7', 'gen-8', 'meta', 'videos']
    with NtfsLike([S.record_path(dataset), P.pointer_path(dataset)]) as program:
        S.write_json_atomic(S.record_next_path(dataset), {'record': None, 'generation': 8, 'marker': None,
                                                          'replaced': [2, 4711]})
        H.settle(dataset)                                               # the swap's note was still there
    assert 'gen-2' in inside(dataset) and not program.refused
    H.delete_dataset(dataset)
    assert content(dataset) == 'copied in under the replaced number', 'the student sees it before he deletes it'


def test_a_whole_dataset_copied_back_by_hand_is_the_dataset(ns, tmp_path):
    dataset = make(ns, n=2)
    shutil.copytree(dataset, tmp_path / 'backup')
    swap(dataset, 'edited')
    shutil.copytree(tmp_path / 'backup', dataset, dirs_exist_ok=True)   # Explorer: replace the files
    assert content(dataset) == 'old'
    swap(dataset, 'edited again')
    assert content(dataset) == 'edited again'
    assert (dataset / 'gen-3' / FILES[0]).read_text(encoding='utf-8') == 'edited\n', 'and nothing of today is lost'


def test_the_datasets_a_start_has_work_for(ns):
    make(ns, 'fine')
    make(ns, 'recorded', pointer=False)
    fill(make(ns, 'held', n=2) / 'gen-1', 'rest')
    P.mark_path(ns / 'held', 1).touch()
    (ns / 'gone').mkdir()
    P.mark_path(ns / 'gone', 1).touch()
    (ns / 'empty').mkdir()
    fill(ns / 'plain', 'x')
    (ns / 'notizen').mkdir()
    (ns / 'notizen' / 'text.txt').write_text('mine', encoding='utf-8')
    S.write_record(ns / 'only-a-record', swap_steps.record(ns / 'only-a-record', 'x'))
    S.lock_path(ns / 'fine').touch()
    todo = H.leftover_datasets(ns)
    assert todo == {'recorded', 'held', 'gone', 'empty', 'only-a-record'}
    for name in todo:
        H.recover(ns / name)
    assert H.leftover_datasets(ns) == set()
    assert sorted(n for n in os.listdir(ns) if (ns / n).is_dir()) == ['fine', 'held', 'notizen', 'plain', 'recorded']


def test_the_new_content_is_on_the_disk_before_the_pointer_names_it(ns, monkeypatch):
    """A PC switched off at the wall right after an edit: the old folder is gone, so every file of the new one must
    have been flushed before (LevelDB syncs its files before CURRENT, Lucene before segments_N)."""
    dataset = make(ns)
    order, flush, replace, unlink = [], PC._fsync_file, os.replace, os.unlink
    monkeypatch.setattr(PC, '_fsync_file', lambda p: (order.append(Path(p).relative_to(ns).as_posix()), flush(p)))
    monkeypatch.setattr(os, 'replace', lambda s, d: (order.append(Path(d).name), replace(s, d)))
    monkeypatch.setattr(os, 'unlink', lambda p, **k: (order.append(Path(p).name), unlink(p, **k)))
    swap(dataset, 'new')
    before = order[:order.index('gen-2.incomplete')]
    assert {f'ds/gen-2/{f}' for f in FILES} <= set(before) and '.ds.sync.next.json' in before
    assert order.index('gen-2.incomplete') < order.index('current'), 'whole before it is the dataset'


# ── the reach: every reader of a dataset asks for its folder ──────────────────

# Where the package turns the dataset root and a name into a path (spec C, C5-05's entry points). It is the dataset's
# own path; the folder with the files is ``live_dir`` of it, asked for by whoever opens one.
ENTRY_POINTS = {
    ('daten/library.py', 'path_of'), ('daten/library.py', 'dataset_names'),
    ('daten/node_service.py', 'path_of'), ('daten/node_service.py', '_interrupted'),
    ('daten/node_service.py', '_busy_locked'), ('daten/node_service.py', 'state_payload'),
    ('daten/node_service.py', '_recover_all'), ('daten/node_service.py', '_leftover_names'),
    ('data_processing/edit_worker.py', 'run_edit'),
    ('data_processing/data_manager.py', '__init__'),
    ('data_processing/data_manager.py', 'download_huggingface_repo'),       # unreachable from the wire (C4-02)
    ('physical_ai_server.py', 'control_hf_server_callback'), ('physical_ai_server.py', 'get_dataset_list_callback'),
}
_JOINS = {'safe_child', 'safe_under', 'confine', 'confine_any'}
_ROOTS = {'self.root', 'save_root_path', 'ns', 'user_path', 'self.DEFAULT_SAVE_ROOT_PATH'}


def test_only_the_entry_points_turn_a_name_into_a_path():
    package, found = PARENT / 'physical_ai_server', set()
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
                    found.add((name, here.name))
                walk(child, here)
        walk(ast.parse(path.read_text(encoding='utf-8')), None)
    assert found == ENTRY_POINTS, 'a new place joins the root and a name: its files are in dataset_paths.live_dir'


SUITES = ('test_daten_*.py', 'test_v3_surgery_*.py', 'test_merge_across_profiles.py')
OWN_LAYOUT = STEPS.with_name('test_daten_generations.py')               # it is in generations by itself
# What an interpreter without the package skips: importorskip's text and `needs_lerobot`'s (CI's python-tests).
NOT_INSTALLED = ('could not import', 'LeRobot only in the server image', 'needs LeRobot >= 0.6')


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
    worker_tests = ast.parse(STEPS.with_name('test_daten_download_worker.py').read_text(encoding='utf-8'))
    renames_only = {node.name for node in worker_tests.body if isinstance(node, ast.FunctionDef)
                    and 'renames_only' in map(ast.unparse, node.decorator_list)}
    assert skipped == renames_only and len(skipped) == 16, 'only the swap by two renames and its cleaner'
    named = [p.name for p in runs.rglob('*gen-*')]
    assert named.count('gen-1') > 50, 'the run was not in generations'
    assert [n for n in named if re.fullmatch(r'\.?gen-\d+\.(sync|session|journal|lock).*', n)] == [], \
        'a sibling file named after a generation instead of its dataset'
