#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A dataset's folder copied over another one of its name (spec C, C5-05): a stick from the other PC, a backup.

Explorer merges two folders of one name and asks for each file that is on both sides: „Dateien überspringen" or
„Dateien ersetzen". The copy may have been taken at any moment, and so may the state it is laid over. Afterwards every
content that was whole is still there whole, and the dataset is the one the pointer names. Before a content's name was
its identity both PCs called their first recording ``gen-1``: their files were mixed, and a mark of the one had the
other's recording removed at the next start.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil

import pytest

from ntfs_like import NtfsLike
from physical_ai_server.data_processing import dataset_paths as P
from physical_ai_server.data_processing import dataset_sync as S
from physical_ai_server.data_processing import hub_sync as H
from physical_ai_server.utils import platform_compat as PC
from swap_steps import FILES, fill, record, swap
from test_dataset_generations import every_crash, later

SKIP, REPLACE = 'überspringen', 'ersetzen'
BOTH_WAYS = pytest.mark.parametrize('conflicts', [SKIP, REPLACE])


@pytest.fixture(autouse=True)
def generations(monkeypatch):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.1)
    monkeypatch.setattr(PC, 'SCAN_WAIT_S', 0.1)
    with PC.patience(3600.0):
        yield


@pytest.fixture()
def pcs(tmp_path):
    """The namespace folders of two PCs."""
    folders = tmp_path / 'pc-a' / 'lena-schmidt', tmp_path / 'pc-b' / 'lena-schmidt'
    for folder in folders:
        folder.mkdir(parents=True)
    return folders


def recorded(ns, text, name='ds'):
    """A first recording, as the recorder leaves it."""
    dataset = ns / name
    fill(P.live_dir(dataset), text)
    H.settle(dataset)
    S.write_record(dataset, record(dataset, text))
    return dataset


def contents(dataset):
    """``{folder: text}`` of every content with all its files of one state, marked or not."""
    out = {}
    for folder in [dataset, *(dataset.iterdir() if dataset.is_dir() else ())]:
        texts = {(folder / f).read_text(encoding='utf-8').strip() if (folder / f).is_file() else None for f in FILES}
        if len(texts) == 1 and None not in texts:
            out[folder.name] = texts.pop()
    return out


def owned(dataset):
    """Those of them nobody has marked, deleted or replaced: what must never go."""
    live, replaced = P.live_dir(dataset), (S.pending_record(dataset) or {}).get('replaced')
    return {name: text for name, text in contents(dataset).items() if name == live.name or name != replaced and not any(
        (dataset / f'{name}.{sign}').exists() for sign in ('incomplete', 'deleted'))}


def shown(dataset):
    return contents(dataset).get(P.live_dir(dataset).name)


def lay(source, dataset, conflicts):
    """Explorer, one folder over another one of the same name."""
    for folder, _, files in os.walk(source):
        there = dataset / Path(folder).relative_to(source)
        there.mkdir(parents=True, exist_ok=True)
        for file in files:
            if conflicts == REPLACE or not (there / file).exists():
                shutil.copy2(Path(folder) / file, there / file)


def laid_over(source, dataset, conflicts):
    """Copies, starts the app twice, and holds it to the promise. Answers what is shown. (One exception: another state
    of the SAME content, by its name, laid over it.)"""
    before, comes = owned(dataset), owned(source)
    names_there = {name.split('.')[0] for name in os.listdir(dataset)} if dataset.is_dir() else set()
    names_there.add((S.pending_record(dataset) or {}).get('replaced'))      # replaced today, and its record still held
    pointer = P.pointer_path(source if conflicts == REPLACE or not P.pointer_path(dataset).exists() else dataset)
    names = P.live_dir(pointer.parent).name if pointer.exists() else None
    lay(source, dataset, conflicts)
    now = shown(dataset)
    for _ in range(2):
        H.recover(dataset)
        after = contents(dataset)
        lost = {name: text for name, text in before.items() if after.get(name) != text == comes.get(name, text)}
        assert not lost, f'gone or mixed: {lost}; there is {after}'
        lost = {name: text for name, text in comes.items() if after.get(name) != text and name not in names_there}
        assert not lost, f'the copy did not arrive: {lost}; there is {after}'
        assert shown(dataset) == now, 'a start shows another one'
        if names in after:
            assert P.live_dir(dataset).name == names, 'not the one the pointer names'
    return now


@BOTH_WAYS
def test_two_first_recordings_lie_side_by_side(pcs, conflicts):
    """No edit, no mark, nothing held: three files of A and one of B were ONE dataset, and B's recording was gone."""
    a, b = recorded(pcs[0], 'A: 10 episodes'), recorded(pcs[1], 'B: 20 episodes')
    more = P.live_dir(b) / 'videos' / 'cam' / 'chunk-000' / 'file-007.mp4'
    more.write_text('B', encoding='utf-8')
    assert laid_over(a, b, conflicts) == {SKIP: 'B: 20 episodes', REPLACE: 'A: 10 episodes'}[conflicts]
    assert sorted(contents(b).values()) == ['A: 10 episodes', 'B: 20 episodes'] and more.is_file()


@BOTH_WAYS
def test_two_first_recordings_whose_pointer_was_refused_lie_side_by_side(pcs, conflicts):
    """A scanner held the first pointer until the app was closed: neither has one."""
    datasets = [ns / 'ds' for ns in pcs]
    for dataset, text in zip(datasets, 'AB'):
        fill(P.live_dir(dataset), text)
    later(P.live_dir(datasets[1]), 60)
    assert laid_over(*datasets, conflicts) == 'B', 'the last one written'
    assert sorted(contents(datasets[1]).values()) == ['A', 'B']


def _held(ns):
    return sorted(ns.glob('ds/gen-*/data/chunk-000/*')) + sorted(ns.glob('ds/gen-*/videos/cam/chunk-000/*'))


HELD_OR_NOT = pytest.mark.parametrize('held', [
    lambda ns: (), _held, lambda ns: [*_held(ns), S.record_path(ns / 'ds')]], ids=['free', 'held', 'held, its record too'])


@BOTH_WAYS
@HELD_OR_NOT
@pytest.mark.parametrize('what', ['swap', 'delete'])
def test_a_stick_taken_at_any_moment_harms_no_dataset_of_another_pc(tmp_path, pcs, what, held, conflicts):
    """PC A edited or deleted while a player held the old video, or the copy was made in the middle of it. The mark that
    came along named ``gen-1``, and PC B's next start removed its own 20 episodes."""
    seen = set()
    for step, ns in every_crash(tmp_path, what, lambda ns: recorded(ns, 'A'), held):
        if not (ns / 'ds').is_dir():
            continue
        own = pcs[1] / f'{step}'
        own.mkdir()
        dataset = recorded(own, 'B: 20 episodes')
        seen.add(laid_over(ns / 'ds', dataset, conflicts))
        assert 'B: 20 episodes' in contents(dataset).values(), step
    assert seen == ({'B: 20 episodes'} if conflicts == SKIP else {'A', 'new'} if what == 'swap' else
                    {'A', 'B: 20 episodes'})


@BOTH_WAYS
@HELD_OR_NOT
@pytest.mark.parametrize('what, recorded_on', [('swap', False), ('swap', True), ('delete', False)])
def test_a_backup_laid_over_at_any_moment_costs_nothing_of_today(tmp_path, what, recorded_on, held, conflicts):
    """A power cut right after an edit was committed, then the backup: the edited dataset was taken for one that never
    was, and went. Deleted by mistake while a program held a file of it, then copied back: it was removed again."""
    seen = set()
    for step, ns in every_crash(
            tmp_path, what, lambda ns: shutil.copytree(recorded(ns, 'old'), ns.parent / 'backup'), held):
        dataset = ns / 'ds'
        if recorded_on and shown(dataset) == 'new':
            fill(P.live_dir(dataset), 'new and 20 more')
        seen.add(laid_over(ns.parent / 'backup', dataset, conflicts))
    today = {'new and 20 more' if recorded_on else 'new'} if what == 'swap' and conflicts == SKIP else set()
    assert seen == {'old', *today}


@BOTH_WAYS
def test_a_copy_from_the_middle_of_an_edit_harms_no_later_state(tmp_path, conflicts):
    """The same PC: the copy holds a half-built content and its mark; meanwhile the edit was made and recorded into."""
    for step, ns in every_crash(tmp_path, 'swap', lambda ns: recorded(ns, 'v1')):
        dataset = ns.parent / 'today' / 'ds'
        shutil.copytree(ns / 'ds', dataset)
        H.recover(dataset)
        swap(dataset, 'v2')
        fill(P.live_dir(dataset), 'v2 and 20 more')
        laid_over(ns / 'ds', dataset, conflicts)
        assert 'v2 and 20 more' in contents(dataset).values(), step


@BOTH_WAYS
def test_a_copy_from_the_middle_of_a_session_harms_nobody(pcs, conflicts):
    """It has no video yet. With „ersetzen" it is the dataset, incomplete as it was copied; B's own is there whole."""
    a, b = pcs[0] / 'ds', recorded(pcs[1], 'B: 20 episodes')
    live = P.live_dir(a)
    fill(live, 'A')
    H.settle(a)
    shutil.rmtree(live / 'videos')
    laid_over(a, b, conflicts)
    assert list(contents(b).values()) == ['B: 20 episodes'] and (b / live.name / FILES[0]).is_file()
    H.drop_content(b) if conflicts == REPLACE else None                   # what the next Start does with it
    assert shown(b) == 'B: 20 episodes'
