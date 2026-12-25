# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""With generations nothing that the images' layout left behind changes a dataset that stands (2026-12-24).

There an edit moves folders by their names, and what it leaves when it dies says what to undo: a journal, a backup, builds. On
Windows such a thing comes only with a copy by hand, from a robot of today beside a dataset of the app. The undoing took it for
its own twice: a dead split was settled by whoever came next (``settle_edit``), and a journal with a backup beside a newer
dataset made the next start delete that dataset with every content it had, for its folder has the name a backup goes back to.

So here every leftover, alone and in pairs, lies beside an older, an equal, a newer and no dataset; the app starts twice; then
the page does everything it offers. The takes are known by their length, as in ``test_an_edit_that_died.py``.
"""

import ast
import itertools
import json
from pathlib import Path
import shutil

import pytest

pytest.importorskip('av')
pytest.importorskip('pyarrow')
pytest.importorskip('huggingface_hub')

from daten_timeout import per_test_time_limit  # noqa: E402,F401
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from test_an_edit_that_died import _next_steps, Folder, NEW, OLD  # noqa: E402

TEST_TIMEOUT_S = 600.0
COPIED = (6, 7)                             # the takes of the robot's dataset
STANDS = {'an older one': (6,), 'an equal one': COPIED, 'a newer one': (*COPIED, 15), 'none': None}


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    return Folder(tmp_path.resolve(), monkeypatch)


def _journal(folder, **told):
    old, new = folder.ns / OLD, folder.ns / NEW
    files = S.files_manifest(folder.base / 'robot')
    return json.dumps({'op': 'split', 'path': str(old), 'new': str(new), 'records': {
        'path': {'v': 1, 'repo_id': f'lena/{OLD}', 'files': files}, 'new': {'v': 1, 'repo_id': f'lena/{NEW}'}}, **told})


def _leftovers(folder):
    """``{what: puts it there}``: each kind of file and folder an edit, a download or a lesson of the images' layout leaves."""
    old, new, robot = folder.ns / OLD, folder.ns / NEW, folder.dataset(folder.base / 'robot', COPIED)

    def tree(to):
        return lambda: shutil.copytree(robot, to)

    def text(to, said):
        return lambda: to.write_text(said, encoding='utf-8')
    far = folder.base / 'another PC' / 'lena'
    return {
        **{f'X{suffix}': tree(Path(f'{old}{suffix}')) for suffix in S.RESERVED_SUFFIXES},
        'the new one\'s build': tree(Path(f'{new}.tmp_edit')), 'the new one': tree(new),
        'the journal': text(S.journal_path(old), _journal(folder)),
        'a journal without hashes': text(S.journal_path(old), _journal(folder, records={})),
        'a journal cut off': text(S.journal_path(old), _journal(folder)[:40]), 'an empty journal': text(S.journal_path(old), '{}'),
        'a journal of another PC': text(S.journal_path(old), _journal(folder, path=str(far / OLD), new=str(far / NEW))),
        'the next record': text(S.record_next_path(old), json.dumps(
            {'record': {'v': 1, 'repo_id': f'lena/{OLD}', 'hub_sha': 'd' * 40}, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})),
        'the record': text(S.record_path(old), json.dumps({'v': 1, 'repo_id': f'lena/{OLD}', 'hub_sha': 'd' * 40, 'files': {}})),
        'a crash marker': text(S.session_marker_path(old), '{}'),
        'a crash marker with its note': text(S.session_marker_path(old), json.dumps({'holds': {
            'folder': OLD, 'there': {'data': None}, 'small': {'info.json': ''}}}))}


def _put(folder, stands, plain, *kinds):
    shutil.rmtree(folder.ns)
    shutil.rmtree(folder.base / 'another PC', ignore_errors=True)
    folder.dataset(P.new_dir(folder.ns / 'omx_f_anderer'), (9, 10))
    HS.recover(folder.ns / 'omx_f_anderer')
    if STANDS[stands]:
        folder.dataset(folder.ns / OLD if plain else P.new_dir(folder.ns / OLD), STANDS[stands])
        if not plain:
            HS.recover(folder.ns / OLD)
    there = _leftovers(folder)
    for kind in kinds:
        there[kind]()


def _copied(folder):
    """What only a copy by hand put there, to the last file: every name the images' layout reserves but „Beide behalten“'s."""
    ours = tuple(s for s in S.RESERVED_SUFFIXES if s not in HS.COPY_SUFFIXES)
    return {str(p.relative_to(folder.ns)): p.read_bytes() if p.is_file() else None for p in folder.ns.rglob('*')
            if p.relative_to(folder.ns).parts[0].endswith((*ours, *(f'{s}.lock' for s in ours), '.journal.json'))}


def _files(dataset):
    """Every file of a dataset that stands. The pointer of a plain one is written by the first start."""
    return {str(p.relative_to(dataset)): p.read_bytes() for p in dataset.rglob('*') if p.is_file() and p.name != 'current'}


KINDS = [*(f'X{suffix}' for suffix in S.RESERVED_SUFFIXES), 'the new one\'s build', 'the new one', 'the journal',
         'a journal without hashes', 'a journal cut off', 'an empty journal', 'a journal of another PC', 'the next record',
         'the record', 'a crash marker', 'a crash marker with its note']
SAME_FILE = [{k for k in KINDS if 'journal' in k}, {k for k in KINDS if 'crash marker' in k}]


@pytest.mark.parametrize('stands, plain', [*((s, False) for s in STANDS), *((s, True) for s in STANDS if s != 'none')], ids=[
    *(f'{s} in a generation' for s in STANDS), *(f'{s} plain, as it was copied' for s in STANDS if s != 'none')])
def test_a_start_beside_any_leftover_changes_no_dataset(folder, stands, plain):
    assert set(_leftovers(folder)) == set(KINDS)
    pairs = [(k,) for k in KINDS] + [p for p in itertools.combinations(KINDS, 2) if not any(set(p) <= s for s in SAME_FILE)]
    wrong = []
    for kinds in pairs:
        _put(folder, stands, plain, *kinds)
        page = folder.page()
        standing = {name: _files(folder.ns / name) for name in page}
        copies = _copied(folder)
        folder.service().recover_all()
        folder.service().recover_all()
        if folder.page() != page or {name: _files(folder.ns / name) for name in page} != standing:
            wrong.append((kinds, page, '->', folder.page()))
        elif _copied(folder) != copies:
            wrong.append((kinds, 'what was copied is another', {p for p in {*copies, *_copied(folder)} if p.count('/') < 2}))
        elif (folder.base / 'another PC').exists():
            wrong.append((kinds, 'a folder at the path of another PC'))
    assert not wrong, '\n'.join(map(str, [f'{len(wrong)} of {len(pairs)}', *wrong[:12]]))


@pytest.mark.parametrize('stands', [s for s in STANDS if s != 'none'])
def test_whatever_the_page_does_beside_a_leftover_costs_only_what_it_says(folder, stands):
    wrong, tried = [], 0
    for kinds in [(k,) for k in KINDS] + [('X.bak_edit', 'the journal'), ('X.bak_edit', 'X.tmp_edit'),
                                          ('the new one\'s build', 'the journal')]:
        _put(folder, stands, False, *kinds)
        folder.service().recover_all()
        page, here, copies = folder.page(), folder.base / 'here', _copied(folder)
        shutil.rmtree(here, ignore_errors=True)
        shutil.copytree(folder.ns, here)
        ever = {t for takes in page.values() for t in takes}
        for what, whose, step, removes in _next_steps(folder, page):
            folder.put_back(here)
            done = step()
            folder.service().recover_all()
            tried += 1
            now = {t for takes in folder.page().values() for t in takes}
            shown_elsewhere = {t for n in page if n != whose for t in page[n]}
            gone = ever - now - (removes - shown_elsewhere if done else set())
            left = {p: said for p, said in _copied(folder).items() if not p.endswith('.journal.json')}
            if gone or not done or left != {p: said for p, said in copies.items() if not p.endswith('.journal.json')}:
                wrong.append((kinds, what, whose, 'gone', gone, 'done', done, page, '->', folder.page(),
                              'what was copied is another', sorted(p for p in {*left, *copies} if p.count('/') < 1)))
    assert not wrong, '\n'.join(map(str, [f'{len(wrong)} of {tried}', *wrong[:12]]))
    assert tried > 100


BY_NAME = {'data_editor_v3.py': {'recover_split'}, 'hub_sync.py': {'remove_backup', 'drop_backup', 'keep_under_a_name', '_promote_next'}}


def test_who_undoes_by_a_folders_name_refuses_to_run_with_generations(folder):
    """So that the next caller nobody thought of fails in a test, not on a student's disk."""
    for undo, *more in ((E.recover_split,), (HS.remove_backup,), (HS.drop_backup,), (HS.keep_under_a_name, folder.ns / OLD, None),
                        (HS._promote_next, S.record_next_path(folder.ns / OLD))):
        with pytest.raises(RuntimeError, match="images' layout"):
            undo(folder.ns / OLD, *more)
    for name, functions in BY_NAME.items():
        tree = ast.parse((Path(HS.__file__).parent / name).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                first = next((n for n in node.body if not isinstance(n, ast.Expr) or not isinstance(n.value, ast.Constant)), None)
                asks = 'only_in_the_images_layout' in ast.unparse(first)
                assert asks is (node.name in functions), f'{name}::{node.name}'
