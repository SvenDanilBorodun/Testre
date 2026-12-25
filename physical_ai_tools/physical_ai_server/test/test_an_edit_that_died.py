# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A take is gone only when the student removed it from every dataset that showed it (2026-12-24).

Every edit that replaces a dataset or touches several of them dies before each of its changes on the disk. Then the app
starts, reads the split's journal or cannot, or does not start at all; then the student does whatever the page offers, the
page as it is now or as it was before the app started, on every dataset it shows, while somebody holds the others; then the
app starts twice. Death is a copy of the folder as it was in that moment, so nothing of ours tidies up behind it. In the
images' layout and in generations, as on Windows.

What it found: a split was undone to a backup that was being removed (``hub_sync.remove_backup``). With generations a dead
split showed the moved takes twice, and whoever came next, or the app's start, took the new dataset away and with it the
take the student had just deleted from the old one (``hub_sync.part_of``: nobody sees them twice now). And a dataset that
was invisible for the moment gave its name to a new one, for which its backup went (``data_editor_v3._is_taken``).

The service, the edits and the download are the real ones. Only the engine that cuts and joins the takes is a stand-in: here
each take has a length of its own, by which it is known, and a dataset is whole while every file its tables name is there.
"""

import collections
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import types

import pytest

pytest.importorskip('av')
pa = pytest.importorskip('pyarrow')
pq = pytest.importorskip('pyarrow.parquet')
pytest.importorskip('huggingface_hub')

from daten_timeout import per_test_time_limit  # noqa: E402,F401
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import edit_worker, hub_sync as HS  # noqa: E402
from physical_ai_server.data_processing import v3_surgery as V  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from test_v3_surgery_layout import build_dataset, default_motion  # noqa: E402

TEST_TIMEOUT_S = 600.0                      # the longest, the split, took 17 s on a workstation under load (2026-12-24)
OLD, NEW, OTHER = 'omx_f_alt', 'omx_f_neu', 'omx_f_anderer'
HEAD = 'c' * 40
GENERATION = re.compile('gen-[0-9a-f]{8}')


class Folder:
    """A student's folder, its service and its workers, all in this process."""

    def __init__(self, base, monkeypatch):
        self.root, self.base = base / 'datasets', base
        self.ns = self.root / 'lena'
        self.ns.mkdir(parents=True)
        for name, lengths in ((OLD, (6, 7, 8)), (OTHER, (9, 10))):
            self.dataset(P.new_dir(self.ns / name) if P.generations_on() else self.ns / name, lengths)
            HS.recover(self.ns / name)                    # with generations it writes the pointer
        self.online = self.dataset(base / 'online' / OLD, (11, 12))
        self._known, self.seen = {}, {}                   # seen: the digests a page of before still has
        self.journal_answers = True
        read = Path.read_text

        def answer(path, *a, **k):
            if not self.journal_answers and path.name.endswith('.journal.json') and path.exists():
                raise OSError(5, 'Input/output error', str(path))
            return read(path, *a, **k)
        monkeypatch.setattr(Path, 'read_text', answer)
        monkeypatch.setattr(V, 'assemble', lambda out, parts, repo_id, **k: self.dataset(
            out, tuple(int(source.episodes[take]['length']) for source, take in parts)))
        monkeypatch.setattr(V, 'verify_or_raise', lambda out, parts: None)
        monkeypatch.setattr(V, 'episode_identity', V._rows_identity)          # the length; these videos are made anew, not cut
        loader = types.ModuleType('physical_ai_server.data_processing.lerobot_local')
        loader.LeRobotDataset = lambda repo_id, root=None, **k: None
        monkeypatch.setitem(sys.modules, loader.__name__, loader)
        for name, answer in {
                'head_of': lambda api, repo: HEAD, 'tree_view': lambda *a: {'trees': {}},
                '_listing': lambda *a: {'meta/info.json': {'size': 1}},
                '_verify_against_listing': lambda tmp, listing, progress=None: S.files_manifest(tmp)}.items():
            monkeypatch.setattr(HS, name, answer)
        self.api = types.SimpleNamespace(
            dataset_info=lambda repo, **k: types.SimpleNamespace(siblings=[], private=False),
            snapshot_download=lambda repo, local_dir, **k: shutil.copytree(self.online, local_dir, dirs_exist_ok=True))

    def dataset(self, where, lengths):
        """One with takes of these lengths, each combination encoded once."""
        made = self.base / 'made' / '-'.join(map(str, lengths))
        if not made.exists():
            build_dataset(made, lengths=lengths, motion=lambda ep, n, joints: default_motion(n, n, joints))
        shutil.copytree(made, where, dirs_exist_ok=True)
        return where

    def service(self):
        node = types.SimpleNamespace(on_recording=False, data_manager=None, hf_api_worker=None, robot_type='omx_f',
                                     get_logger=lambda: types.SimpleNamespace(info=lambda *a: None))
        out = NS.DatenService(node, root=self.root, ros=False, start_threads=False, token_reader=lambda: '',
                              secret=b's' * 32, spawn=lambda f, *a: f(*a))
        out._sleep = lambda seconds: None
        out._account = lambda: 'lena'
        out._task_name = lambda name: name
        out.run_edit_process = lambda payload, job_id=None: edit_worker.run_edit(payload, root=self.root)
        return out

    def do(self, action, **args):
        service = self.service()
        said = service.command(action, json.dumps(args))
        job = service.state_payload()['jobs'][-1] if said['success'] else {'state': said['code']}
        return job['state'] == 'done'

    def takes(self, name):
        """The takes of a dataset the page shows, else None."""
        root = P.live_dir(self.ns / name)
        if not (root / 'meta' / 'info.json').is_file():
            return None
        key = tuple((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(root.rglob('*')))
        if key not in self._known:
            self._known[key] = [int(t['length']) for t in V.Source(root).episodes] if V.has_its_files(root) else None
        return self._known[key]

    def page(self):
        return {n: takes for n in sorted(S.listed_names(self.ns)) for takes in [self.takes(n)] if takes}

    def digest(self, name):
        return self.seen.get(name) or S.meta_digest(P.live_dir(self.ns / name))

    def picture(self):
        """What lies there, for „this moment was tried already“. How much of a build is there, or of what is being thrown
        away, is all one: no step looks into it. Nor does the random name of a generation matter, only what it holds."""
        files, names = [], {}
        for path in sorted(self.ns.rglob('*')):
            where = path.relative_to(self.ns)
            generation = next((n for n in where.parts[1:2] if GENERATION.fullmatch(n)), None)
            passing = '.tmp_' in where.parts[0] or HS.TRASH_SUFFIX in where.parts[0] or generation and generation in {
                *P.read_layout(self.ns / where.parts[0]).marked, *P.read_layout(self.ns / where.parts[0]).deleted}
            if generation:
                inside = '' if passing else str(sorted((str(p.relative_to(path)), p.stat().st_size) for p in path.rglob('*')))
                names.setdefault(generation, hashlib.sha1(inside.encode()).hexdigest())
            if '.lock' not in path.name and not (passing and len(where.parts) > 1 + bool(generation)):
                files.append((str(where), path.read_bytes() if path.is_file() else b''))
        return tuple(sorted((_renamed(where, names), hashlib.sha1(_renamed(text.decode('latin-1'), names).encode()).hexdigest())
                            for where, text in files))

    def put_back(self, moment):
        shutil.rmtree(self.ns)
        shutil.copytree(moment, self.ns)

    def edit(self, op, name, **args):
        return self.do('edit', op=op, dataset=f'lena/{name}', meta_digest=self.digest(name), owner_ns='lena', **args)

    def merge(self, names, new):
        return self.do('edit', op='merge', new_name=new, owner_ns='lena',
                       datasets=[{'id': f'lena/{n}', 'meta_digest': self.digest(n)} for n in names])

    def load_online(self, name):
        try:
            HS.download(self.api, f'lena/{OLD}', HEAD, self.ns / name, mode='replace', meta_digest=self.digest(name),
                        disk_floor=None)
        except HS.Refused:
            return False
        return True

    def keep_both(self, name):
        copy = HS.tmp_path_of(self.ns / name, 'keep')
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(self.online, copy)
        return edit_worker.run_edit({'mode': 'union', 'dataset_path': str(self.ns / name), 'hub_copy_path': str(copy),
                                     'base_copy_path': None, 'hub_sha': HEAD, 'hub_trees': {}}, root=self.root)['success']

    def lesson(self, name, length, cut_off=False):
        """A take recorded by a release that asks nobody first: its own files behind those that are there, then its row. Cut
        off, it is the rows and pictures alone, which „Reparieren“ would keep, and the crash marker."""
        root = P.live_dir(self.ns / name)
        if not root.exists():
            if not P.generations_on():
                return self.dataset(root, (length,))
            self.dataset(P.new_dir(self.ns / name), (length,))
            return HS.recover(self.ns / name)
        one, info = self.dataset(self.base / 'one' / f'{length}', (length,)), json.loads((root / 'meta/info.json').read_text())
        n, before = len(list((root / 'data').rglob('*.parquet'))), info['total_frames']
        rows = pq.read_table(one / V.DEFAULT_DATA_PATH.format(chunk_index=0, file_index=0))
        for column, value in (('episode_index', [info['total_episodes']] * length), ('index', range(before, before + length))):
            rows = rows.set_column(rows.column_names.index(column), column, [list(value)])
        pq.write_table(rows, root / V.DEFAULT_DATA_PATH.format(chunk_index=0, file_index=n))
        for video in sorted(one.glob('videos/*/chunk-000/file-000.mp4')):
            shutil.copy2(video, root / video.relative_to(one).with_name(f'file-{n:03d}.mp4'))
        S.session_marker_path(self.ns / name).write_text('{}', encoding='utf-8')
        if cut_off:
            return
        row = pq.read_table(one / 'meta/episodes/chunk-000/file-000.parquet').to_pylist()[0]
        row.update({c: n for c in row if c.endswith('/file_index')}, episode_index=info['total_episodes'],
                   dataset_from_index=before, dataset_to_index=before + length)
        pq.write_table(pa.Table.from_pylist([row]), root / f'meta/episodes/chunk-000/file-{n:03d}.parquet')
        info.update(total_episodes=info['total_episodes'] + 1, total_frames=before + length)
        (root / 'meta/info.json').write_text(json.dumps(info), encoding='utf-8')
        S.session_marker_path(self.ns / name).unlink()

    def moments(self, edit):
        """The folder before each change that ``edit`` makes in it, each picture once, and as it is at the end."""
        seen, out, watching = set(), [], [True]

        def keep():
            picture = self.picture()
            if picture not in seen:
                seen.add(picture)
                out.append(self.base / 'moments' / f'{len(out):03d}')
                shutil.copytree(self.ns, out[-1])

        def hook(event, args):
            changes = event in ('os.rename', 'os.remove', 'os.rmdir', 'os.mkdir') or (
                event == 'open' and isinstance(args[2], int) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
            if watching[0] and changes:
                watching[0] = False
                keep()
                watching[0] = True
        sys.addaudithook(hook)
        done = edit()
        watching[0] = False
        assert done
        keep()
        return out


def _renamed(text, names):
    return GENERATION.sub(lambda found: names.get(found[0], 'gone'), text)


@pytest.fixture(params=['generations'] if PC.WINDOWS else ['today', 'generations'])
def folder(tmp_path, monkeypatch, request):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', request.param == 'generations')
    return Folder(tmp_path.resolve(), monkeypatch)


# {the edit: (how it is started, the takes of OLD it is meant to remove)}
EDITS = {
    'split': (lambda f: f.edit('split', OLD, episodes=[1, 2], new_name='neu'), ()),
    'delete': (lambda f: f.edit('delete', OLD, episodes=[1]), (1,)),
    'merge': (lambda f: f.merge((OLD, OTHER), 'neu'), ()),
    'the online version over it': (lambda f: f.load_online(OLD), (0, 1, 2)),
    'keep both': (lambda f: f.keep_both(OLD), ()),
}


def _next_steps(folder, page):
    """``(what, on which dataset, how, the takes it removes there)``."""
    yield 'nothing', None, lambda: True, set()
    for name, takes in page.items():
        elsewhere = {t for other in page if other != name for t in page[other]}
        twice = [n for n, take in enumerate(takes) if take in elsewhere] or [0]
        if len(takes) > 1:
            yield 'a take is deleted', name, lambda n=name, e=twice[:1]: folder.edit('delete', n, episodes=e), {takes[twice[0]]}
            yield 'the second take is deleted', name, lambda n=name: folder.edit('delete', n, episodes=[1]), {takes[1]}
            yield 'a take is split off', name, lambda n=name, e=twice[:1]: folder.edit(
                'split', n, episodes=e, new_name='noch-einer'), set()
        yield 'the dataset is deleted', name, lambda n=name: folder.do(
            'delete_dataset', dataset=f'lena/{n}', meta_digest=folder.digest(n)), set(takes)
        yield 'the online version is loaded', name, lambda n=name: folder.load_online(n), set(takes)
        yield 'a Start asks what was cut off', name, lambda n=name: E.settle_edit(folder.ns / n) or True, set()
    for name in {OLD, NEW} - set(page):
        yield 'another one gets the name', OTHER, lambda n=name: folder.edit(
            'split', OTHER, episodes=[0], new_name=n.removeprefix('omx_f_')), set()
    if len(page) > 1:
        yield 'all are merged', '*', lambda: folder.merge(sorted(page), 'alle'), set()


@pytest.mark.parametrize('edit', EDITS)
def test_nothing_after_an_edit_that_died_costs_a_take_nobody_removed(folder, edit):
    start, meant = EDITS[edit]
    before = folder.page()
    ever = {t for takes in before.values() for t in takes} - {before[OLD][n] for n in meant}
    tried, wrong = set(), []
    for number, moment in enumerate(folder.moments(lambda: start(folder))):
        for app, old_page in (('starts', False), ('starts', True), ('starts and cannot read the journal', False),
                              ('starts and cannot read the journal', True), ('runs on', False)):
            folder.put_back(moment)
            folder.seen, page = {}, folder.page()
            seen = {n: folder.digest(n) for n in page} if old_page else {}
            folder.journal_answers = app != 'starts and cannot read the journal'
            if app != 'runs on':
                folder.service().recover_all()
            folder.journal_answers = True
            picture = folder.picture(), str(page if old_page else None)
            if picture in tried or old_page and page == folder.page():
                continue
            tried.add(picture)
            here = folder.base / 'here'
            shutil.rmtree(here, ignore_errors=True)
            shutil.copytree(folder.ns, here)
            page, app = page if old_page else folder.page(), app + ', the page is of before' * old_page
            for what, whose, step, removes in _next_steps(folder, page):
                folder.seen = seen
                folder.put_back(here)
                held = [n for n in page if whose not in (None, '*', n)]
                locks = [HS.stage_lock(folder.ns / n) for n in held]
                there = {n: P.live_dir(folder.ns / n) for n in held}
                done = step()
                missing = [n for n in held if not there[n].is_dir()]
                for lock in locks:
                    HS.release_lock(lock)
                folder.service().recover_all()
                folder.service().recover_all()
                folder.seen, now = {}, folder.page()
                shown_elsewhere = {t for n in page if n != whose for t in page[n]}
                gone = ever - {t for takes in now.values() for t in takes} - (removes - shown_elsewhere if done else set())
                # Nor does our own unfinished build bring one back that he deleted, or show one twice (what an older release
                # left may: ``hub_sync._only_here``). Merged is copied, and an online version is not what was here.
                stand = collections.Counter(t for takes in now.values() for t in takes)
                more = [t for t, n in stand.items() if n > max(1 - (done and t in removes - shown_elsewhere),
                                                               sum(takes.count(t) for takes in page.values()))
                        and whose != '*' and not old_page and what != 'the online version is loaded']
                left = [str(p.relative_to(folder.ns)) for p in (*folder.ns.iterdir(), *folder.ns.glob('*/gen-*'))
                        if p.name.endswith((*S.RESERVED_SUFFIXES, '.journal.json', '.next.json', '.incomplete', '.deleted', '.unfinished'))
                        or GENERATION.fullmatch(p.name) and p != P.live_dir(p.parent)]
                if gone or more or missing or left:
                    wrong.append((number, f'the app {app}', what, whose, f'{len(gone)} takes gone', 'back or twice', more, 'removed while held', missing,
                                  'never tidied up', left, sorted(p.name for p in moment.iterdir())))
    assert not wrong, '\n'.join(map(str, wrong[:10]))
    assert len(tried) > 3, 'the edit was not caught in its middle'


def _merged(folder, name, lengths):
    """Others merged under a name by a release that asked nobody: it built them where a dead edit had its build."""
    root = folder.ns / name
    shutil.rmtree(f'{root}.tmp_edit', ignore_errors=True)
    S.record_next_path(root).unlink(missing_ok=True)
    folder.dataset(root, lengths)
    S.write_record(root, {'v': 1, 'repo_id': f'lena/{name}', 'files': S.files_manifest(root)})


def _since(folder, page):
    """What a release that settles nothing first let the student do after the worker had died: ``(what, how, removes)``."""
    def then(*steps):
        return lambda: [step() for step in steps]
    without_new = then(lambda: folder.do('delete_dataset', dataset=f'lena/{NEW}', meta_digest=folder.digest(NEW)))
    for name in (OLD, NEW):
        yield f'a lesson named {name}', then(lambda n=name: folder.lesson(n, 15)), set()
        if name in page and not (name == NEW and P.generations_on()):       # there every recorder's note takes the half back
            yield f'half a lesson on {name}', then(lambda n=name: folder.lesson(n, 15, cut_off=True)), set()
        elif not P.generations_on():                                        # there the name of a dead edit is never free
            yield f'others merged as {name}', then(lambda n=name: _merged(folder, n, (17, 18))), set()
            if name == NEW and OLD in page:
                yield 'the old one and another merged as the new one', then(
                    lambda: _merged(folder, NEW, (*folder.takes(OLD), 17))), set()
    yield 'a lesson on both', then(*(lambda n=n: folder.lesson(n, 15 + k) for k, n in enumerate((OLD, NEW)))), set()
    if NEW in page:
        gone = set(page[NEW]) - {t for name in page if name != NEW for t in page[name]}
        yield 'the new one deleted', without_new, gone
        yield 'the new one deleted, then a lesson', then(without_new, lambda: folder.lesson(OLD, 15)), gone
        yield 'the new one deleted, then half a lesson', then(without_new, lambda: folder.lesson(OLD, 15, cut_off=True)), gone


@pytest.mark.parametrize('edit', EDITS)
def test_what_came_after_an_edit_had_died_stays(folder, edit):
    """Undoing a split put the backup over the take that had been recorded since (2026-12-24). Whoever settles a dead edit
    may find a dataset that went on, or another one, under either name, with a whole take more or the half of one."""
    start, meant = EDITS[edit]
    before = folder.page()
    ever = {t for takes in before.values() for t in takes} - {before[OLD][n] for n in meant}
    wrong, tried = [], 0
    for moment in folder.moments(lambda: start(folder)):
        folder.put_back(moment)
        page = folder.page()
        for what, step, removes in _since(folder, page):
            folder.put_back(moment)
            files = {p.read_bytes() for p in folder.ns.rglob('file-*')}
            step()
            files = {p.read_bytes() for p in folder.ns.rglob('file-*')} - files if 'half' in what else set()
            saw = [t for takes in folder.page().values() for t in takes]
            recorded = set(saw) & {15, 16, 17, 18}
            folder.service().recover_all()
            folder.service().recover_all()
            now, tried = folder.page(), tried + 1
            shown = [t for takes in now.values() for t in takes]
            gone = (ever - removes | recorded) - set(shown)
            half = files - {p.read_bytes() for p in folder.ns.rglob('file-*')}
            # With the new one deleted only the backup of both halves is left, and nothing says why.
            double = {t for t in shown if shown.count(t) > max(1, saw.count(t))} if 'deleted' not in what else set()
            if gone or half or double:
                wrong.append((what, 'takes gone', gone, 'twice', double, 'files of half a take gone', len(half), page, '->', now,
                              sorted(p.name for p in moment.iterdir())))
    assert not wrong, '\n'.join(map(str, [len(wrong), *wrong[:10]]))
    assert tried > 6


@pytest.mark.parametrize('lost', [None, 'meta/info.json', 'meta/tasks.parquet', 'meta/stats.json', 'the first table', 'the newest table',
                                  'data/chunk-000/file-000.parquet', 'videos/observation.images.scene/chunk-000/file-000.mp4'])
def test_a_backup_is_whole_only_with_every_file_it_had(tmp_path, lost):
    root = build_dataset(tmp_path / OLD, lengths=(6, 7, 8))
    first = root / 'meta' / 'episodes' / 'chunk-000' / 'file-000.parquet'
    table = pq.read_table(first)                          # a dataset of several sessions has a table of each
    pq.write_table(table.slice(2), first.with_name('file-001.parquet'))
    pq.write_table(table.slice(0, 2), first)
    if lost:
        {'the first table': first, 'the newest table': first.with_name('file-001.parquet')}.get(lost, root / lost).unlink()
    assert V.has_its_files(root) is (lost is None)
