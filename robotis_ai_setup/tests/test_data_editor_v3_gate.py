"""data_editor_v3 on the Daten 2.0 engine + dataset_edit_callback routing (deps-free).

The engine (``v3_surgery``: pyarrow/PyAV, LeRobot inside its functions) is
STUBBED here by a fake with the same surface (``Source``, ``assemble``,
``verify_or_raise``, ``episode_identity``, ``check_compatible``,
``SurgeryError``) that writes plain directory trees and remembers the parts it
was asked for — so these tests judge data_editor_v3's own contract: German
pre-validation BEFORE any engine call; the swap (tmp → verify → bak → promote →
re-check → drop bak) leaving the source byte-untouched on every failure; the
split's two promotions as ONE transaction, also across a crash between the
renames (the journal recovery); the three-way union's parts are exactly
``dataset_sync.plan_keep_both``'s; every promoted output's record carries
``files``. The real engine is tested in ``physical_ai_server/test/test_v3_*.py``
and, with LeRobot, in the image (``.github/scripts/daten_smoke.py``).

The callback routing: ``dataset_edit_callback`` hands the edit to the node's
Daten service when there is one (``run_edit_blocking``), else routes v3.0 to
data_editor_v3 and v2.1 to the legacy DataEditor, refuses mixed versions in
German, and maps DataEditError to a German response.message.
"""

import ast
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

from timeout_guard import BoundedTestCase  # V1-3: a hang fails within the limit

REPO_ROOT = Path(__file__).resolve().parents[2]
PKG_ROOT = REPO_ROOT / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server'
V3_PATH = PKG_ROOT / 'data_processing' / 'data_editor_v3.py'
WORKER_PATH = PKG_ROOT / 'data_processing' / 'edit_worker.py'
DATASET_PATHS_PATH = PKG_ROOT / 'data_processing' / 'dataset_paths.py'
COMMUNICATOR_PATH = PKG_ROOT / 'communication' / 'communicator.py'
SYNC_PATH = PKG_ROOT / 'data_processing' / 'dataset_sync.py'
TEXTS_PATH = PKG_ROOT / 'daten' / 'texts_de.py'

ENGINE_NAME = 'physical_ai_server.data_processing.v3_surgery'


# ---- shared helpers ------------------------------------------------------------

def _stub(name, **attrs):
    mod = sys.modules.get(name) or types.ModuleType(name)
    sys.modules[name] = mod
    for k, v in attrs.items():
        setattr(mod, k, v)
    return mod


def _load_by_path(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = _load_by_path('_gate_dataset_sync', SYNC_PATH)
T = _load_by_path('_gate_texts_de', TEXTS_PATH)


def _exec_or_unregister(spec, module, canonical):
    """exec_module, never leaving a half-built husk in sys.modules (a module
    whose exec raised would be handed to every LATER test module)."""
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(canonical, None)
        raise
    return module


# ---- the fake engine -------------------------------------------------------------

class _SurgeryError(RuntimeError):
    def __init__(self, code, detail=''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code
        self.detail = detail


class _Engine:
    """Mutable behaviour of the fake v3_surgery."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.assemble_calls = []
        self.on_assemble = None          # hook(out, parts) -> may raise
        self.verify_fail = set()         # output names whose verify fails
        self.incompatible = []           # failing MERGE_CHECKS ids
        self.broken = set()              # dataset names integrity() refuses
        self.not_checked = {}            # dataset name LeRobot alone refuses -> is it known to be this PC
        self.unreadable = set()          # dataset names Source() refuses
        self.one_short = set()           # dataset names whose episode table holds one less than info.json counts
        self.unsalvageable = {}          # dataset name salvage() refuses -> its code
        self.salvage_keep = {}           # dataset name -> how many of the first episodes salvage() proves whole
        self.half = set()                # dataset names that lost some of their files
        self.damaged = {}                # dataset name -> {episode: the code prove() raises}
        self.undecodable = {}            # output name -> source episodes whose copy verify() cannot decode


ENGINE = _Engine()
MERGE_CHECKS = ('version', 'robot', 'fps', 'cameras', 'joints', 'video', 'stats', 'scene_camera', 'record_rule')


class _FakeSource:
    def __init__(self, root):
        self.root = Path(root)
        if self.root.name in ENGINE.unreadable:
            raise _SurgeryError('layout', 'ArrowInvalid')
        try:
            info = json.loads((self.root / 'meta' / 'info.json').read_text())
        except Exception as e:  # noqa: BLE001
            raise _SurgeryError('layout', type(e).__name__) from e
        self.info = info
        self.ids = json.loads((self.root / 'ids.json').read_text())
        self.episodes = [{'episode_index': i, 'length': 10, 'tasks': ['Lege den Würfel ab.']} for i in range(info['total_episodes'] - (self.root.name in ENGINE.one_short))]
        self.video_keys = ['observation.images.gripper']


class _NotChecked(Exception):
    pcs = True


def _fake_integrity(root):
    if Path(root).name in ENGINE.not_checked:
        error = _NotChecked('LeRobot does not load it')
        error.pcs = ENGINE.not_checked[Path(root).name]
        raise error
    if Path(root).name in ENGINE.broken:
        raise _SurgeryError('broken', 'fake')
    return _FakeSource(root)


def _fake_salvage(root, name='', progress=None):
    assert name == Path(root).name
    if name in ENGINE.unsalvageable:
        raise _SurgeryError(ENGINE.unsalvageable[name], 'fake')
    src = _FakeSource(root)
    keep = ENGINE.salvage_keep.get(name, len(src.episodes))
    src.left_out = list(range(keep, len(src.episodes)))
    src.episodes, src.ids = src.episodes[:keep], src.ids[:keep]
    src.skipped = ['meta/episodes/chunk-000/file-001.parquet']
    return src


def _fake_prove(src, ep):
    code = ENGINE.damaged.get(src.root.name, {}).get(ep)
    if code:
        raise _SurgeryError(code, 'fake')


def _fake_check_compatible(sources):
    return [(len(sources) < 2 or c not in ENGINE.incompatible, c) for c in MERGE_CHECKS]    # one alone always fits itself


def _fake_episode_identity(src, ep):
    return src.ids[ep]


class _FakeTakes:
    def __init__(self, src):
        self.src, self.rows = src, dict(enumerate(src.ids[:len(src.episodes)]))

    def where(self, other, ep):
        return [mine for mine, take in self.rows.items() if take == other.rows[ep]]

    def holds_all(self, other):
        return set(other.rows.values()) <= set(self.rows.values())


def _fake_takes_of(root):
    try:
        return _FakeTakes(_FakeSource(root))
    except _SurgeryError:
        return None


def _fake_assemble(out, parts, repo_id, *, progress=None):
    out = Path(out)
    ENGINE.assemble_calls.append({'out': out, 'parts': [(str(s.root), e) for s, e in parts],
                                  'repo_id': repo_id})
    if out.exists():
        raise _SurgeryError('exists')
    bad = [c for ok, c in _fake_check_compatible(list({id(s): s for s, _ in parts}.values())) if not ok]
    if bad:
        raise _SurgeryError('incompatible', ','.join(bad))
    if ENGINE.on_assemble is not None:
        ENGINE.on_assemble(out, parts)
    _write_tree(out, [s.ids[e] for s, e in parts])
    (out / 'BUILT').write_text(repo_id)
    for i in range(len(parts)):
        if progress:
            progress('copy', i + 1, len(parts))


def _fake_verify_or_raise(out, parts):
    if Path(out).name in ENGINE.verify_fail:
        raise _SurgeryError('verify_failed', 'fake')
    bad = {n for n, (_, ep) in enumerate(parts) if ep in ENGINE.undecodable.get(Path(out).name, ())}
    if bad:
        error = _SurgeryError('verify_failed', 'fake')
        error.parts = bad
        raise error


def _install_engine_stub():
    _stub('physical_ai_server')
    _stub('physical_ai_server.data_processing')
    eng = types.ModuleType(ENGINE_NAME)
    eng.SurgeryError = _SurgeryError
    eng.NotChecked = _NotChecked
    eng.Source = _FakeSource
    eng.check_compatible = _fake_check_compatible
    eng.episode_identity = _fake_episode_identity
    eng.takes_of = _fake_takes_of
    eng.Takes = _FakeTakes
    eng.tasks_of = lambda src, ep: src.episodes[ep]['tasks']
    eng.assemble = _fake_assemble
    eng.verify_or_raise = _fake_verify_or_raise
    eng.integrity = _fake_integrity
    eng.salvage = _fake_salvage
    eng.has_its_files = lambda root: Path(root).name not in ENGINE.half
    eng.prove = _fake_prove
    eng.MERGE_CHECKS = MERGE_CHECKS
    sys.modules[ENGINE_NAME] = eng
    return eng


def _write_tree(root, ids, version='v3.0', marker=''):
    """A dataset-shaped tree: meta/info.json, meta/episodes, data, videos, and
    ids.json (the fake engine's episode identities)."""
    root = Path(root)
    (root / 'meta' / 'episodes' / 'chunk-000').mkdir(parents=True, exist_ok=True)
    (root / 'data' / 'chunk-000').mkdir(parents=True, exist_ok=True)
    cam = root / 'videos' / 'observation.images.gripper' / 'chunk-000'
    cam.mkdir(parents=True, exist_ok=True)
    (root / 'meta' / 'info.json').write_text(json.dumps({
        'codebase_version': version, 'total_episodes': len(ids)}), encoding='utf-8')
    (root / 'meta' / 'episodes' / 'chunk-000' / 'file-000.parquet').write_text('meta ' + ','.join(ids))
    (root / 'data' / 'chunk-000' / 'file-000.parquet').write_text('data ' + ','.join(ids))
    (cam / 'file-000.mp4').write_text('mp4 ' + ','.join(ids))
    (root / 'ids.json').write_text(json.dumps(list(ids)))
    if marker:
        (root / marker).write_text(marker)
    return root


def _make_v3_tree(root, total_episodes, version='v3.0', marker=''):
    return _write_tree(root, [f'{Path(root).name}:{i}' for i in range(total_episodes)], version, marker)


def _make_backup(src, total_episodes, marker=''):
    """Of an older edit of ``src``: it has more of the same episodes, or fewer."""
    return _write_tree(Path(f'{src}.bak_edit'), [f'{Path(src).name}:{i}' for i in range(total_episodes)], marker=marker)


def _make_v21_tree(root, total_episodes):
    (root / 'meta').mkdir(parents=True, exist_ok=True)
    (root / 'meta' / 'info.json').write_text(json.dumps({
        'codebase_version': 'v2.1', 'total_episodes': total_episodes}), encoding='utf-8')


def _make_corrupt_info_tree(root, total_episodes=3):
    _make_v3_tree(root, total_episodes)
    (root / 'meta' / 'info.json').write_text('{"codebase_version": "v3.0", "total_episo', encoding='utf-8')


def _make_versionless_info_tree(root, total_episodes=3):
    _make_v3_tree(root, total_episodes)
    (root / 'meta' / 'info.json').write_text(json.dumps({'total_episodes': total_episodes}), encoding='utf-8')


def _ids(root):
    return json.loads((Path(root) / 'ids.json').read_text())


def _files(root):
    out = {}
    for p in sorted(Path(root).rglob('*')):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and rel.startswith(('data/', 'meta/episodes/', 'videos/')):
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _load_v3_module():
    """Load data_editor_v3 ONCE under its canonical dotted name (communicator.py
    catches DataEditError by class identity: the same module object)."""
    canonical = 'physical_ai_server.data_processing.data_editor_v3'
    if canonical in sys.modules:
        return sys.modules[canonical]
    _stub('physical_ai_server')
    _stub('physical_ai_server.data_processing')
    spec = importlib.util.spec_from_file_location(canonical, str(V3_PATH))
    module = importlib.util.module_from_spec(spec)
    sys.modules[canonical] = module
    _exec_or_unregister(spec, module, canonical)
    sys.modules['physical_ai_server.data_processing'].data_editor_v3 = module
    return module


def _load_dataset_paths_module():
    canonical = 'physical_ai_server.data_processing.dataset_paths'
    _stub('physical_ai_server')
    _stub('physical_ai_server.data_processing')
    if canonical not in sys.modules:
        spec = importlib.util.spec_from_file_location(canonical, str(DATASET_PATHS_PATH))
        module = importlib.util.module_from_spec(spec)
        sys.modules[canonical] = module
        _exec_or_unregister(spec, module, canonical)
    module = sys.modules[canonical]
    sys.modules['physical_ai_server.data_processing'].dataset_paths = module
    return module


def _load_worker_module():
    canonical = 'physical_ai_server.data_processing.edit_worker'
    _load_dataset_paths_module()
    if canonical in sys.modules:
        return sys.modules[canonical]
    spec = importlib.util.spec_from_file_location(canonical, str(WORKER_PATH))
    module = importlib.util.module_from_spec(spec)
    sys.modules[canonical] = module
    _exec_or_unregister(spec, module, canonical)
    sys.modules['physical_ai_server.data_processing'].edit_worker = module
    return module


class _Base(BoundedTestCase):

    @classmethod
    def setUpClass(cls):
        cls._saved_engine = sys.modules.get(ENGINE_NAME)
        _install_engine_stub()
        cls.v3 = _load_v3_module()

    @classmethod
    def tearDownClass(cls):
        if cls._saved_engine is None:
            sys.modules.pop(ENGINE_NAME, None)
        else:
            sys.modules[ENGINE_NAME] = cls._saved_engine

    def setUp(self):
        _install_engine_stub()
        ENGINE.reset()
        self.tmpdir = Path(tempfile.mkdtemp(prefix='v3gate_')).resolve()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)


class DataEditorV3ModuleTest(_Base):

    # -- version gate ------------------------------------------------------------

    def test_is_v3_dataset(self):
        v3 = self.tmpdir / 'student' / 'ds_v3'
        _make_v3_tree(v3, 3)
        v21 = self.tmpdir / 'student' / 'ds_v21'
        _make_v21_tree(v21, 3)
        self.assertTrue(self.v3.is_v3_dataset(v3))
        self.assertFalse(self.v3.is_v3_dataset(v21))
        self.assertFalse(self.v3.is_v3_dataset(self.tmpdir / 'missing'))

    def test_is_v21_dataset_positive_only(self):
        v21 = self.tmpdir / 's' / 'ds_v21'
        _make_v21_tree(v21, 3)
        v3 = self.tmpdir / 's' / 'ds_v3'
        _make_v3_tree(v3, 3)
        corrupt = self.tmpdir / 's' / 'ds_corrupt'
        _make_corrupt_info_tree(corrupt, 3)
        versionless = self.tmpdir / 's' / 'ds_nover'
        _make_versionless_info_tree(versionless, 3)
        self.assertTrue(self.v3.is_v21_dataset(v21))
        self.assertFalse(self.v3.is_v21_dataset(v3))
        self.assertFalse(self.v3.is_v21_dataset(corrupt))
        self.assertFalse(self.v3.is_v21_dataset(versionless))
        self.assertFalse(self.v3.is_v21_dataset(self.tmpdir / 's' / 'missing'))

    # -- pre-validation fires BEFORE the engine --------------------------------------

    def test_delete_corrupt_info_is_german_beschaedigt_no_engine(self):
        src = self.tmpdir / 's' / 'ds'
        _make_corrupt_info_tree(src, 3)
        before = (src / 'meta' / 'info.json').read_text()
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [1])
        self.assertIn('beschädigt', str(ctx.exception))
        self.assertEqual(ENGINE.assemble_calls, [])
        self.assertEqual((src / 'meta' / 'info.json').read_text(), before)

    def test_delete_prevalidation_german_and_no_engine_call(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3)
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [])
        self.assertIn('Keine Episoden', str(ctx.exception))
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [7])
        self.assertIn('gibt es nicht', str(ctx.exception))
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [0, 1, 2])
        self.assertIn('Alle Episoden', str(ctx.exception))
        self.assertEqual(ENGINE.assemble_calls, [])

    def test_delete_missing_dataset_german(self):
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(self.tmpdir / 'nope'), [0])
        self.assertIn('nicht gefunden', str(ctx.exception))

    # -- delete: the swap -------------------------------------------------------------

    def test_delete_happy_path_builds_the_complement_and_swaps(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 4, marker='ORIGINAL')
        S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'hub_sha': 'a' * 40,
                             'local_digest': 'old', 'display_name': 'Würfel'})
        progress = []
        remaining = self.v3.delete_episodes_v3(str(src), [1, 3], progress=lambda *a: progress.append(a))
        self.assertEqual(remaining, 2)
        call = ENGINE.assemble_calls[0]
        self.assertEqual(call['out'], src.parent / 'ds.tmp_edit')
        self.assertEqual(call['repo_id'], 'student/ds')
        self.assertEqual([e for _, e in call['parts']], [0, 2])
        self.assertEqual(_ids(src), ['ds:0', 'ds:2'])
        self.assertFalse((src / 'ORIGINAL').exists())
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())
        self.assertFalse((src.parent / 'ds.bak_edit').exists())
        rec = S.read_record(src)
        self.assertEqual(rec['files'], _files(src), 'the promoted output carries files')
        self.assertEqual((rec['hub_sha'], rec['display_name'], rec['local_digest']),
                         ('a' * 40, 'Würfel', 'old'), 'a delete keeps the rest of the record')
        self.assertEqual({p[0] for p in progress}, {'prepare', 'copy', 'verify', 'swap'})

    def test_a_record_less_delete_gets_a_record_with_files(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3)
        self.v3.delete_episodes_v3(str(src), [0])
        self.assertEqual(S.read_record(src), {'v': 1, 'repo_id': 'student/ds', 'files': _files(src)})

    def test_a_failed_verify_keeps_the_source_untouched(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3, marker='ORIGINAL')
        ENGINE.verify_fail.add('ds.tmp_edit')
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [1])
        self.assertEqual(str(ctx.exception), T.VERIFY_FAILED_DE)
        self.assertEqual(ctx.exception.code, 'verify_failed')
        self.assertTrue((src / 'ORIGINAL').exists())
        self.assertEqual(_ids(src), ['ds:0', 'ds:1', 'ds:2'])
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())
        self.assertFalse((src.parent / 'ds.bak_edit').exists())

    def test_an_engine_refusal_is_its_german_sentence(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3, marker='ORIGINAL')

        def unaligned(out, parts):
            Path(out).mkdir(parents=True)
            raise _SurgeryError('unaligned', 'x')
        ENGINE.on_assemble = unaligned
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.delete_episodes_v3(str(src), [1])
        self.assertEqual(str(ctx.exception), T.UNALIGNED_DE)
        self.assertEqual(ctx.exception.code, 'unaligned')
        self.assertTrue((src / 'ORIGINAL').exists())
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())

    def test_delete_promote_failure_restores_original(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3, marker='ORIGINAL')
        real_rename = Path.rename

        def failing_second_rename(self_path, target):
            if str(self_path).endswith('.tmp_edit'):
                raise OSError('simulated promote failure')
            return real_rename(self_path, target)
        with mock.patch.object(Path, 'rename', failing_second_rename):
            with self.assertRaises(self.v3.DataEditError) as ctx:
                self.v3.delete_episodes_v3(str(src), [1])
        self.assertIn('wiederhergestellt', str(ctx.exception))
        self.assertTrue((src / 'ORIGINAL').exists())
        self.assertFalse((src.parent / 'ds.bak_edit').exists())
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())
        self.assertFalse(S.record_next_path(src).exists())

    def test_delete_clears_stale_artifacts(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_v3_tree(src, 3, marker='ORIGINAL')
        (src.parent / 'ds.tmp_edit').mkdir()
        (src.parent / 'ds.tmp_edit' / 'junk').write_text('x')
        (src.parent / 'ds.bak_edit').mkdir()
        self.assertEqual(self.v3.delete_episodes_v3(str(src), [0]), 2)
        self.assertEqual(_ids(src), ['ds:1', 'ds:2'])

    # -- merge ----------------------------------------------------------------------

    def test_merge_happy_path_all_episodes_in_order(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a', 2)
        b = _make_v3_tree(self.tmpdir / 'student' / 'b', 3)
        S.write_record(a, {'v': 1, 'repo_id': 'student/a', 'private': True})
        out = self.tmpdir / 'student' / 'merged'
        said = self.v3.merge_datasets_v3([str(a), str(b)], str(out), display_name='Alles')
        self.assertEqual(said, (5, 0))
        self.assertEqual(_ids(out), ['a:0', 'a:1', 'b:0', 'b:1', 'b:2'])
        rec = S.read_record(out)
        self.assertEqual((rec['repo_id'], rec['display_name'], rec['private']), ('student/merged', 'Alles', True))
        self.assertEqual(rec['files'], _files(out))
        self.assertFalse((out.parent / 'merged.tmp_edit').exists())

    def _dataset_that_says(self, name, private, **record):
        root = _write_tree(self.tmpdir / 'student' / name, [f'{name}:0', f'{name}:1'])
        if private != 'no record':
            S.write_record(root, {'v': 1, 'repo_id': f'student/{name}', **({} if private is None else {'private': private}), **record})
        return root

    def _says(self, name):
        """What the upload dialog reads: private, public or nothing, and then whom it can ask."""
        rec = S.read_record(self.tmpdir / 'student' / name)
        return rec.get('private'), rec.get('made_of')

    def test_a_merge_is_as_private_as_what_goes_in(self):
        """Private as soon as one is known to be, wherever it stands. Unknown stays unknown: „private“ cannot be trained, and
        „public“ would be a claim. Only what nobody knows is asked about later."""
        for says, merged in (
                ((False, True), (True, None)), ((True, False), (True, None)), ((False, False), (False, None)),
                ((None, False), (None, ['student/d0'])), ((False, None), (None, ['student/d1'])),
                (('no record', False), (None, ['student/d0'])), ((None, True), (True, None)), ((True, 'no record'), (True, None)),
                ((False, False, True), (True, None)), ((False, True, False), (True, None)),
                ((None, False, 'no record'), (None, ['student/d0', 'student/d2'])), ((False, None, True), (True, None))):
            with self.subTest(says=says):
                roots = [self._dataset_that_says(f'd{n}', private) for n, private in enumerate(says)]
                self.v3.merge_datasets_v3([str(r) for r in roots], str(self.tmpdir / 'student' / 'm'))
                self.assertEqual(self._says('m'), merged)
                shutil.rmtree(self.tmpdir / 'student')

    def test_a_merge_of_merged_ones_forgets_nothing(self):
        merge = lambda out, *names: self.v3.merge_datasets_v3(                                                     # noqa: E731
            [str(self.tmpdir / 'student' / n) for n in names], str(self.tmpdir / 'student' / out))
        for name, private in (('public', False), ('open', False), ('unknown', None), ('private', True)):
            self._dataset_that_says(name, private)
        merge('pp', 'public', 'open')
        merge('pu', 'public', 'unknown')
        merge('ps', 'public', 'private')
        merge('twice_unknown', 'pp', 'pu')
        merge('at_last_private', 'twice_unknown', 'ps')
        self.assertEqual([self._says(n) for n in ('pp', 'pu', 'ps', 'at_last_private')],
                         [(False, None), (None, ['student/unknown']), (True, None), (True, None)])
        self.assertEqual(self._says('twice_unknown'), (None, ['student/pu', 'student/unknown']))

    def test_a_split_is_suggested_as_the_dataset_would_be(self):
        for private, new in ((True, (True, None)), (False, (False, None)), (None, (None, ['student/d'])),
                             ('no record', (None, ['student/d']))):
            with self.subTest(private=private):
                src = self._dataset_that_says('d', private)
                self.v3.split_episodes_v3(str(src), [0], str(src.with_name('part')))
                self.assertEqual(self._says('part'), new)
                self.assertEqual(self._says('d'), (None if private == 'no record' else private, None), 'and it stays as it was')
                shutil.rmtree(src.parent)

    def test_an_edit_in_place_changes_nothing_about_who_may_see_it(self):
        for private in (True, False, None):
            src = self._dataset_that_says('d', private, made_of=['student/before'])
            self.v3.delete_episodes_v3(str(src), [0])
            self.assertEqual(self._says('d'), (private, ['student/before']))
            shutil.rmtree(src.parent)

    def test_an_episode_that_several_datasets_have_is_merged_once(self):
        """The first one keeps it, in its order. What one dataset has twice is the student's own, and stays twice."""
        out = self.tmpdir / 'student' / 'merged'
        for sources, merged, doubles in (
                ((['p', 'q'], ['q', 'r'], ['r', 'p']), ['p', 'q', 'r'], 3),
                ((['p', 'q'], ['p', 'q']), ['p', 'q'], 2),                          # all of one are doubles
                ((['p', 'p'], ['p', 'q']), ['p', 'p', 'q'], 1),
                ((['p'], ['q', 'p', 'p']), ['p', 'q', 'p'], 1),
                ((['p', 'p'], ['p'], ['p', 'p', 'p']), ['p', 'p', 'p'], 3)):
            with self.subTest(sources=sources):
                roots = [_write_tree(self.tmpdir / 'student' / f's{n}', ids) for n, ids in enumerate(sources)]
                self.assertEqual(self.v3.merge_datasets_v3([str(r) for r in roots], str(out)), (len(merged), doubles))
                self.assertEqual(_ids(out), merged)
                self.assertEqual([_ids(r) for r in roots], [list(ids) for ids in sources])
                shutil.rmtree(self.tmpdir / 'student')

    def test_a_dataset_that_gives_no_episode_is_judged_all_the_same(self):
        """All of its episodes are doubles, so the engine never sees it: one of another camera window went through."""
        ENGINE.incompatible = ['scene_camera']
        a, b = (_write_tree(self.tmpdir / 'student' / name, ids) for name, ids in (('a', ['p', 'q']), ('b', ['q'])))
        with self.assertRaises(self.v3.DataEditError) as e:
            self.v3.merge_datasets_v3([str(a), str(b)], str(a.with_name('m')))
        self.assertEqual((e.exception.code, str(e.exception)), ('incompatible', T.incompatible_de(['scene_camera'])))
        self.assertEqual(sorted(p.name for p in a.parent.iterdir() if p.is_dir()), ['a', 'b'])

    def test_a_merge_needs_the_room_of_what_it_writes(self):
        a, b = (_write_tree(self.tmpdir / 'student' / name, ids) for name, ids in (('a', ['p', 'q']), ('b', ['q', 'r'])))
        size = [sum(p.stat().st_size for p in root.rglob('*') if p.is_file()) for root in (a, b)]
        need = size[0] + size[1] // 2
        H = self.v3._load_sibling('data_processing', 'hub_sync')
        for free, room in ((10 ** 9 + need - 1, False), (10 ** 9 + need, True)):
            with mock.patch.object(H, '_disk_free', lambda path: free):
                if room:
                    self.assertEqual(self.v3.merge_datasets_v3([str(a), str(b)], str(a.with_name('m'))), (3, 1))
                    continue
                with self.assertRaises(self.v3.DataEditError) as e:
                    self.v3.merge_datasets_v3([str(a), str(b)], str(a.with_name('m')))
                self.assertEqual((e.exception.code, str(e.exception)), ('disk', T.disk_edit_de(free, need)))
                self.assertEqual(sorted(p.name for p in a.parent.iterdir() if p.is_dir()), ['a', 'b'])

    def test_merge_rejects_single_source_and_an_existing_output(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a', 2)
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a)], str(self.tmpdir / 'out'))
        self.assertIn('mindestens zwei', str(ctx.exception))
        b = _make_v3_tree(self.tmpdir / 'student' / 'b', 2)
        out = self.tmpdir / 'occupied'
        out.mkdir()
        (out / 'something').write_text('x')
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(str(ctx.exception), T.EXISTS_DE)
        self.assertEqual(ENGINE.assemble_calls, [])

    def test_merge_failure_cleans_output(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a', 2)
        b = _make_v3_tree(self.tmpdir / 'student' / 'b', 3)
        out = self.tmpdir / 'student' / 'merged'

        def explode(o, parts):
            Path(o).mkdir(parents=True, exist_ok=True)
            (Path(o) / 'partial').write_text('x')
            raise RuntimeError('boom')
        ENGINE.on_assemble = explode
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(str(ctx.exception), T.RUN_EDIT_FAILED_DE)
        self.assertFalse(out.exists())
        self.assertFalse((out.parent / 'merged.tmp_edit').exists())

    def test_an_incompatible_merge_names_the_checks_in_german(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a', 2)
        b = _make_v3_tree(self.tmpdir / 'student' / 'b', 3)
        ENGINE.incompatible = ['stats']
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(self.tmpdir / 'student' / 'm'))
        self.assertEqual(str(ctx.exception), 'Diese Datensätze lassen sich nicht zusammenführen: Statistiken.')
        self.assertEqual(ctx.exception.code, 'incompatible')

    # -- split: two outputs, one transaction ----------------------------------------

    def test_split_moves_the_chosen_episodes_into_a_new_dataset(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 5)
        S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'hub_sha': 'b' * 40, 'private': False})
        new = self.tmpdir / 'student' / 'ds_neu'
        kept, moved = self.v3.split_episodes_v3(str(src), [1, 4], str(new), display_name='Neu')
        self.assertEqual((kept, moved), (3, 2))
        self.assertEqual(_ids(new), ['ds:1', 'ds:4'])
        self.assertEqual(_ids(src), ['ds:0', 'ds:2', 'ds:3'])
        rec_new, rec_src = S.read_record(new), S.read_record(src)
        self.assertEqual((rec_new['display_name'], rec_new['private'], rec_new['files']), ('Neu', False, _files(new)))
        self.assertEqual((rec_src['hub_sha'], rec_src['files']), ('b' * 40, _files(src)))
        for leftover in ('ds.tmp_edit', 'ds_neu.tmp_edit', 'ds.bak_edit', '.ds.journal.json'):
            self.assertFalse((src.parent / leftover).exists(), leftover)

    def test_split_refusals(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        taken = _make_v3_tree(self.tmpdir / 'student' / 'taken', 1)
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.split_episodes_v3(str(src), [1], str(taken))
        self.assertEqual(str(ctx.exception), T.EXISTS_DE)
        for bad in ([], [0, 1, 2], [5]):
            with self.assertRaises(self.v3.DataEditError):
                self.v3.split_episodes_v3(str(src), bad, str(self.tmpdir / 'student' / 'neu'))
        self.assertEqual(ENGINE.assemble_calls, [])

    def _split_until_rename(self, n_ok, ids=None):
        """Run a split whose (n_ok+1)-th promotion rename fails hard (a crash
        between the renames); the journal is left for the recovery."""
        src = _write_tree(self.tmpdir / 'student' / 'ds', ids or [f'ds:{i}' for i in range(4)], marker='ORIGINAL')
        new = self.tmpdir / 'student' / 'ds_neu'
        real_rename = Path.rename
        count = {'n': 0}

        class Crash(BaseException):
            pass

        def renames(self_path, target):
            if str(target).endswith(('/ds', '/ds.bak_edit', '/ds_neu')):
                count['n'] += 1
                if count['n'] > n_ok:
                    raise Crash()
            return real_rename(self_path, target)
        with mock.patch.object(Path, 'rename', renames), \
                mock.patch.object(self.v3, 'recover_split', lambda *a: None):
            if n_ok < 3:
                with self.assertRaises(Crash):
                    self.v3.split_episodes_v3(str(src), [0, 2], str(new), display_name='Neu')
            else:                   # all three renames done, the process dies before the roll forward
                self.v3.split_episodes_v3(str(src), [0, 2], str(new), display_name='Neu')
        self.assertTrue(S.journal_path(src).exists(), 'the crash leaves the journal')
        return src, new

    def test_a_crash_between_the_renames_rolls_back_to_the_original(self):
        for n_ok in (1, 2):
            with self.subTest(renames_done=n_ok):
                src, new = self._split_until_rename(n_ok)
                self.assertEqual(self.v3.recover_split(src), 'back')
                self.assertTrue((src / 'ORIGINAL').exists())
                self.assertEqual(_ids(src), ['ds:0', 'ds:1', 'ds:2', 'ds:3'])
                self.assertFalse(new.exists())
                for leftover in ('ds.tmp_edit', 'ds_neu.tmp_edit', 'ds.bak_edit', '.ds.journal.json'):
                    self.assertFalse((src.parent / leftover).exists(), leftover)
                shutil.rmtree(src.parent)

    def test_a_journal_that_cannot_be_read_just_now_stays(self):
        """One „too many open files“ at the boot removed it, and with it the way back to the episodes the split had moved."""
        src, new = self._split_until_rename(2)
        real = Path.read_text

        def read_text(path, *a, **k):
            if path == S.journal_path(src):
                raise OSError(24, 'Too many open files')
            return real(path, *a, **k)
        with mock.patch.object(Path, 'read_text', read_text), self.assertRaises(OSError):
            self.v3.recover_split(src)
        self.assertEqual(self.v3.recover_split(src), 'back')
        self.assertEqual(_ids(src), ['ds:0', 'ds:1', 'ds:2', 'ds:3'])
        S.journal_path(src).write_text('{', encoding='utf-8')           # a damaged one says nothing, and goes
        self.assertIsNone(self.v3.recover_split(src))
        self.assertFalse(S.journal_path(src).exists())

    def test_a_split_needs_its_own_journal_only_after_a_crash(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 4)
        sync = self.v3._load_sibling('data_processing', 'dataset_sync')
        real = sync.read_json

        def read_json(path):
            if path == S.journal_path(src):
                raise OSError(24, 'Too many open files')
            return real(path)
        with mock.patch.object(sync, 'read_json', read_json):
            self.v3.split_episodes_v3(str(src), [0, 2], str(self.tmpdir / 'student' / 'neu'))
        self.assertEqual((_ids(src), S.journal_path(src).exists()), (['ds:1', 'ds:3'], False))

    def test_a_crash_after_the_last_rename_rolls_forward(self):
        src, new = self._split_until_rename(3)     # never raises: all three renames done
        self.assertEqual(self.v3.recover_split(src), 'forward')
        self.assertEqual(_ids(new), ['ds:0', 'ds:2'])
        self.assertEqual(_ids(src), ['ds:1', 'ds:3'])
        self.assertEqual(S.read_record(new)['files'], _files(new))
        self.assertEqual(S.read_record(src)['files'], _files(src))
        self.assertFalse((src.parent / 'ds.bak_edit').exists())
        self.assertFalse(S.journal_path(src).exists())

    # -- an edit that was cut off is settled before the next one (T-m2, 2026-12-24) ------

    def _unread(self, src):
        """The boot could not read the split's journal: it waits, and ``src`` looks like any other dataset."""
        sync, real = self.v3._load_sibling('data_processing', 'dataset_sync'), S.read_json

        def read_json(path):
            if path == S.journal_path(src):
                raise OSError(5, 'Input/output error')
            return real(path)
        return mock.patch.object(sync, 'read_json', read_json)

    def test_an_edit_on_half_a_split_dataset_settles_it_first_and_is_refused(self):
        """It cleared the backup away, and the moved episodes were nowhere."""
        whole = ['ds:0', 'ds:1', 'ds:2', 'ds:3']
        for edit in (lambda src: self.v3.delete_episodes_v3(str(src), [0]),
                     lambda src: self.v3.split_episodes_v3(str(src), [0], str(src.with_name('anders'))),
                     lambda src: self.v3.merge_datasets_v3([str(src), str(_make_v3_tree(src.with_name('b'), 2))], str(src.with_name('m'))),
                     lambda src: self.v3.union_episodes_v3(str(src), str(_make_v3_tree(src.with_name('ds.tmp_keep'), 2)), None)):
            src, new = self._split_until_rename(2)
            self.assertEqual(_ids(src), ['ds:1', 'ds:3'], 'what the student sees')
            with self._unread(src), self.assertRaises(OSError):
                edit(src)
            self.assertTrue(S.journal_path(src).exists() and Path(f'{src}.bak_edit').exists() and Path(f'{new}.tmp_edit').exists())
            with self.assertRaises(self.v3.DataEditError) as e:
                edit(src)
            self.assertEqual((e.exception.code, str(e.exception)), ('stale', T.STALE_DE))
            self.assertEqual((_ids(src), S.journal_path(src).exists(), Path(f'{src}.bak_edit').exists()), (whole, False, False))
            shutil.rmtree(src.parent)

    def test_a_repair_of_half_a_split_dataset_repairs_the_whole_one(self):
        src, _ = self._split_until_rename(2)
        S.session_marker_path(src).write_text('{}', encoding='utf-8')
        self.assertEqual(self.v3.repair_dataset_v3(str(src))['kept'], 4)
        self.assertFalse(S.session_marker_path(src).exists())

    def test_a_finished_split_only_loses_what_is_left_beside_it(self):
        src, new = self._split_until_rename(3)
        used = dict(S.read_record(new) or {'v': 1, 'repo_id': S.folder_id(new)}, files={'data/x': 'of a lesson since'})
        S.write_record(new, used)
        self.assertEqual(self.v3.delete_episodes_v3(str(src), [0]), 1, 'the student saw exactly this dataset')
        self.assertEqual((_ids(src), _ids(new), S.read_record(new)), (['ds:3'], ['ds:0', 'ds:2'], used))
        self.assertFalse(S.journal_path(src).exists() or Path(f'{src}.bak_edit').exists())

    def test_the_backup_stays_until_the_moved_episodes_are_known_to_be_somewhere(self):
        for harm in (lambda src, new: shutil.rmtree(new), lambda src, new: S.journal_path(src).write_text('{', encoding='utf-8'),
                     lambda src, new: S.write_json_atomic(S.journal_path(src), {'op': 'split'})):
            src, new = self._split_until_rename(3)
            harm(src, new)
            self.assertEqual(self.v3.recover_split(src), 'back')
            self.assertEqual(_ids(src), ['ds:0', 'ds:1', 'ds:2', 'ds:3'])
            self.assertFalse(S.journal_path(src).exists())
            shutil.rmtree(src.parent)

    def test_half_a_backup_never_takes_the_place_of_a_dataset(self):
        """Releases before 2.41.14 removed a backup under its own name. One died in it, the student deleted the new
        dataset, and the split was undone (2026-12-24)."""
        for journal in ('whole', 'damaged'):
            for backup in ('half', 'gone'):
                with self.subTest(journal=journal, backup=backup):
                    src, new = self._split_until_rename(3)
                    shutil.rmtree(new)
                    if journal == 'damaged':
                        S.journal_path(src).write_text('{', encoding='utf-8')
                    ENGINE.half = {'ds.bak_edit'}
                    if backup == 'gone':
                        shutil.rmtree(f'{src}.bak_edit')
                    self.assertEqual(self.v3.delete_episodes_v3(str(src), [0]), 1, 'exactly the dataset he saw')
                    self.assertEqual((_ids(src), [p.name for p in src.parent.iterdir() if '.lock' not in p.name and p.is_dir()]),
                                     (['ds:3'], ['ds']))
                    self.assertFalse(S.journal_path(src).exists())
                    shutil.rmtree(src.parent)

    # -- a dead split whose dataset went on (K-m1, 2026-12-24) --------------------------------

    def _lesson(self, root, take='ds:9'):
        """A take recorded onto it by a release that settled nothing first."""
        (root / 'data' / 'chunk-000' / 'file-001.parquet').write_text(f'data {take}')
        ids = [*_ids(root), take]
        (root / 'ids.json').write_text(json.dumps(ids))
        (root / 'meta' / 'info.json').write_text(json.dumps({'codebase_version': 'v3.0', 'total_episodes': len(ids)}))

    def _what_is_there(self, src):
        self.assertFalse(S.journal_path(src).exists())
        for name in sorted(p.name for p in src.parent.iterdir() if p.is_dir()):
            record = S.read_record(src.with_name(name)) or {}
            for path, sha in (record.get('files') or {}).items():
                self.assertEqual(_files(src.with_name(name)).get(path), sha, f'the record of {name} vouches for what is not there')
        return {p.name: _ids(p) for p in src.parent.iterdir() if p.is_dir()}

    def test_a_split_is_never_undone_over_what_was_recorded_since(self):
        """The take went with the undo. The dataset stays now, and the moved episodes get the new dataset's name."""
        whole, went_on = ['ds:0', 'ds:1', 'ds:2', 'ds:3'], ['ds:1', 'ds:3', 'ds:9']
        for renames, then, there in (
                (2, None, {'ds': went_on, 'ds_neu': ['ds:0', 'ds:2']}),                    # its build is there
                (2, 'half a build', {'ds': went_on, 'ds_neu': whole}),
                (3, 'no build', {'ds': went_on, 'ds_neu': whole}),                          # the new dataset was deleted since
                (3, 'no journal', {'ds': went_on, 'ds_2': whole, 'ds_neu': ['ds:0', 'ds:2']}),
                (2, 'no journal, and it does not open', {'ds': went_on, 'ds_2': whole}),    # half a take may be in it
                (2, 'the new name is taken', {'ds': went_on, 'ds_neu': ['x:0'], 'ds_neu_2': ['ds:0', 'ds:2']})):
            with self.subTest(then=then):
                src, new = self._split_until_rename(renames)
                self._lesson(src)
                if then == 'half a build':
                    ENGINE.half = {'ds_neu.tmp_edit'}
                elif then == 'no build':
                    shutil.rmtree(new)
                elif 'no journal' in str(then):
                    S.journal_path(src).write_text('{', encoding='utf-8')
                    ENGINE.unreadable = {'ds'} if 'open' in then else set()
                elif then == 'the new name is taken':
                    _write_tree(new, ['x:0'])
                self.assertEqual(self.v3.recover_split(src), 'forward')
                self.assertEqual({k: v for k, v in self._what_is_there(src).items() if '.tmp_' not in k}, there)
                if 'ds_neu_2' in there:                                 # not two cards of one title
                    self.assertEqual(S.read_record(src.with_name('ds_neu_2'))['display_name'], 'Neu 2')
                ENGINE.half, ENGINE.unreadable = set(), set()
                shutil.rmtree(src.parent)

    def test_a_dataset_made_under_the_free_name_costs_the_old_one_nothing(self):
        """Dead between the first two renames there is no such dataset, and the student recorded one under its name."""
        src, new = self._split_until_rename(1)
        _write_tree(src, ['x:0'])
        (src / 'meta' / 'edubotics_record_rule.json').write_text('{}')          # of another kind than the old one
        self.assertEqual(self.v3.recover_split(src), 'forward')
        self.assertEqual(self._what_is_there(src), {'ds': ['x:0'], 'ds_neu': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})

    def test_the_new_name_may_be_somebody_elses(self):
        """A download took it after a split had died before its last rename. The backup with the moved episodes went."""
        for used, whose, outcome in ((['y:0'], 'a download', 'back'), (['ds:2', 'ds:9'], 'the split', 'forward')):
            with self.subTest(whose):
                src, new = self._split_until_rename(3)
                shutil.rmtree(new)
                _write_tree(new, used)
                S.write_record(new, {'v': 1, 'repo_id': S.folder_id(new), 'files': _files(new)})
                self.assertEqual(self.v3.recover_split(src), outcome)
                rest = ['ds:1', 'ds:3'] if outcome == 'forward' else ['ds:0', 'ds:1', 'ds:2', 'ds:3']
                self.assertEqual(self._what_is_there(src), {'ds': rest, 'ds_neu': used})
                shutil.rmtree(src.parent)

    def _by_an_older_release(self, root, ids, **record):
        """A dataset it put there without asking what was cut off: a merge clears the build and the backup away first."""
        for stale in (f'{root}.tmp_edit', *([f'{root}.bak_edit'] if record.pop('cleared', False) else [])):
            shutil.rmtree(stale, ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)
        _write_tree(root, ids)
        S.write_record(root, {'v': 1, 'repo_id': S.folder_id(root), 'files': _files(root), **record})

    def test_what_holds_the_episodes_is_known_by_them_and_not_by_its_name(self):
        """Four ways in which 2.41.14 lost takes (c1, 2026-12-24). The student merged under a name that was free or invisible."""
        whole = ['ds:0', 'ds:1', 'ds:2', 'ds:3']

        def others_under_the_old_name(src, new):
            self._by_an_older_release(src, ['x:0', 'y:0'])

        def the_online_version_after_them(src, new):
            """It has one of the old episodes: a common one does not say that the rest had stood."""
            self._by_an_older_release(src, ['ds:1'])

        def the_rest_and_others_under_the_new_name(src, new):
            self._by_an_older_release(new, ['ds:1', 'ds:3', 'y:0'])

        def another_after_the_old_one_was_deleted(src, new):
            S.journal_path(src).unlink()
            self._by_an_older_release(src, ['x:0'])

        def both_edits_died(src, new):
            """A deletion on the rest, dead between its renames as well: it had cleared the split's backup away."""
            shutil.rmtree(f'{src}.bak_edit')
            src.rename(f'{src}.bak_edit')
            _write_tree(Path(f'{src}.tmp_edit'), ['ds:3'])
        for renames, then, there in (
                (1, others_under_the_old_name, {'ds': ['x:0', 'y:0'], 'ds_neu': whole}),
                (1, the_online_version_after_them, {'ds': ['ds:1'], 'ds_neu': whole}),
                (2, the_rest_and_others_under_the_new_name, {'ds': whole, 'ds_neu': ['ds:1', 'ds:3', 'y:0']}),
                (2, another_after_the_old_one_was_deleted, {'ds': ['x:0'], 'ds_2': whole}),
                (2, both_edits_died, {'ds': ['ds:1', 'ds:3'], 'ds_neu': ['ds:0', 'ds:2']}),
                (3, both_edits_died, {'ds': ['ds:1', 'ds:3'], 'ds_neu': ['ds:0', 'ds:2']})):
            with self.subTest(then.__name__, renames=renames):
                src, new = self._split_until_rename(renames)
                then(src, new)
                self.v3.settle_edit(src)
                shutil.rmtree(f'{new}.tmp_edit', ignore_errors=True)
                self.assertEqual(self._what_is_there(src), there)
                shutil.rmtree(src.parent)

    def test_a_dataset_under_the_name_of_one_whose_deletion_died(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 1)
        _make_backup(src, 4)
        for theirs, there in ((['x:0'], {'ds': ['x:0'], 'ds_2': ['ds:0', 'ds:1', 'ds:2', 'ds:3']}), (['ds:3'], {'ds': ['ds:3']})):
            self._by_an_older_release(src, theirs)                      # a merge, or the deletion itself, which had ended
            self.v3.settle_edit(src)
            self.assertEqual(self._what_is_there(src), there)
            shutil.rmtree(src.parent)
            _make_backup(src, 4)

    def test_an_online_version_under_that_name_hides_no_other_episode(self):
        src = self.tmpdir / 'student' / 'ds'
        for build, there in ((['ds:0', 'ds:1', 'ds:2'], ['ds:0', 'ds:1', 'ds:2', 'ds:3']), (None, None)):
            _make_backup(src, 4)
            if build:                                  # the deletion died between its renames, and x came from the Hub since
                _write_tree(Path(f'{src}.tmp_edit'), build)
            _write_tree(src, ['ds:0'])
            self.v3.settle_edit(src)
            self.assertEqual(self._what_is_there(src), {'ds': ['ds:0'], **({'ds_2': there} if there else {})})
            shutil.rmtree(src.parent)

    def test_the_old_copy_of_an_online_version_goes(self):
        """He had asked for it, and it need not share an episode with what it replaced."""
        src = _write_tree(self.tmpdir / 'student' / 'ds', ['ds:7'])
        _write_tree(Path(f'{src}.bak_sync'), ['ds:0', 'ds:1'])
        self.v3.settle_edit(src)
        self.assertEqual((self._what_is_there(src), sorted(p.name for p in src.parent.iterdir() if p.is_dir())), ({'ds': ['ds:7']}, ['ds']))

    def test_what_was_being_thrown_away_is_no_dataset(self):
        """The edit was done, its backup half removed, and the student deleted the dataset: the half came back as a card that
        does not open. While the swap is not done it is all there is, damaged or not: a repair begins with a damaged one."""
        src = self.tmpdir / 'student' / 'ds'
        for sign in ('none', 'the build', 'the note', 'an episode'):
            with self.subTest(sign):
                _make_backup(src, 4)
                ENGINE.unreadable = set() if sign == 'an episode' else {'ds.bak_edit'}
                if sign == 'the build':
                    _write_tree(Path(f'{src}.tmp_edit'), ['ds:1'])
                elif sign == 'the note':
                    S.write_json_atomic(S.record_next_path(src), {'record': None, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
                self.v3.settle_edit(src)
                self.assertEqual(self._what_is_there(src), {} if sign == 'none' else {'ds': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})
                shutil.rmtree(src.parent)

    def test_no_episode_is_there_twice_when_none_had_moved(self):
        """The build of the moved ones became a dataset beside the one that still had them, and a merge doubled them (c2)."""
        def an_episode_deleted_since(src, new):
            self._by_an_older_release(src, ['ds:0', 'ds:2', 'ds:3'])

        def an_undo_that_died_before_it_was_tidy(src, new):
            shutil.rmtree(f'{src}.tmp_edit')
        for then in (an_episode_deleted_since, an_undo_that_died_before_it_was_tidy):
            with self.subTest(then.__name__):
                src, new = self._split_until_rename(0)
                then(src, new)
                left = _ids(src)
                self.v3.recover_split(src)
                self.assertEqual(self._what_is_there(src), {'ds': left})
                shutil.rmtree(src.parent)

    def test_a_recovery_that_is_cut_off_gives_no_episode_two_names(self):
        """Its new name was somebody else's, so the build got a number. The next start found the backup, and named it as well."""
        H = self.v3._load_sibling('data_processing', 'hub_sync')
        for dies_in in ('remove_backup', 'keep_under_a_name'):
            for before in (True, False):
                with self.subTest(dies_in=dies_in, before=before):
                    src, new = self._split_until_rename(2)
                    self._lesson(src)
                    self._by_an_older_release(src.with_name('elsewhere'), ['x:0'])
                    _write_tree(new, ['x:0'])
                    real = getattr(H, dies_in)

                    def dead(*args):
                        if not before:
                            real(*args)
                        raise KeyboardInterrupt
                    with mock.patch.object(H, dies_in, dead), self.assertRaises(KeyboardInterrupt):
                        self.v3.recover_split(src)
                    self.v3.recover_split(src)
                    there = self._what_is_there(src)
                    self.assertEqual((there['ds'], there['ds_neu'], there['ds_neu_2'], 'ds_neu_3' in there),
                                     (['ds:1', 'ds:3', 'ds:9'], ['x:0'], ['ds:0', 'ds:2'], False))
                    shutil.rmtree(src.parent)

    def test_equal_episodes_of_one_dataset_never_hide_the_others(self):
        """The student had one twice, and the split parted the two: a common one does not say that all are there."""
        src, new = self._split_until_rename(2)
        shutil.rmtree(f'{src}.bak_edit')
        self._by_an_older_release(src, ['ds:0', 'ds:3'])
        self.v3.recover_split(src)
        self.assertEqual(self._what_is_there(src), {'ds': ['ds:0', 'ds:3'], 'ds_neu': ['ds:0', 'ds:2']})

    def test_equal_episodes_that_a_split_parted_stay_in_both_halves(self):
        """Every moved one has an equal in the rest, so the takes do not say that they had moved. The split's files do."""
        for renames, lesson in ((3, False), (3, True), (2, True)):
            with self.subTest(renames=renames, lesson=lesson):
                src, new = self._split_until_rename(renames, ids=['p', 'q', 'p', 'p'])
                if lesson:
                    self._lesson(src)
                self.assertEqual(self.v3.recover_split(src), 'forward')
                self.assertEqual(self._what_is_there(src), {'ds': ['q', 'p', *(['ds:9'] if lesson else [])], 'ds_neu': ['p', 'p']})
                shutil.rmtree(src.parent)

    def test_a_dataset_that_gets_a_name_stays_as_private_as_it_was(self):
        """Without a record the upload dialog offered it to everybody (c3). The other one had been given its record, and with
        that a state online and files that are not its own: the upload refused it for good."""
        old = {'v': 1, 'repo_id': 'student/ds', 'display_name': 'Mein Würfel', 'hub_sha': 'a' * 40, 'hub_trees': {'data': 'x'},
               'local_digest': 'd', 'files': {'data/chunk-000/file-000.parquet': 'of the old one'}}
        for private, named in ((True, True), (False, False), (None, None)):
            for by in ('split', 'delete'):
                with self.subTest(by, private=private):
                    if by == 'split':
                        src, new = self._split_until_rename(1)
                        j = S.read_json(S.journal_path(src))
                        for record in j['records'].values():
                            record.pop('private', None)
                            record.update({} if private is None else {'private': private})
                        S.write_json_atomic(S.journal_path(src), j)
                        name, title = 'ds_neu', 'Neu'
                    else:
                        src = self.tmpdir / 'student' / 'ds'
                        _make_backup(src, 4)
                        _write_tree(Path(f'{src}.tmp_edit'), ['ds:1'])
                        record = {**old, **({} if private is None else {'private': private})}
                        S.write_json_atomic(S.record_next_path(src), {'record': record, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
                        name, title = 'ds_2', 'Mein Würfel 2'
                    _write_tree(src, ['x:0'])                            # recorded under the free name, over the old record
                    S.write_record(src, {**old, 'display_name': 'Neu hier', 'private': False})
                    self.v3.settle_edit(src)
                    self.assertEqual(self._what_is_there(src), {'ds': ['x:0'], name: ['ds:0', 'ds:1', 'ds:2', 'ds:3']})
                    rec = S.read_record(src.with_name(name))
                    self.assertEqual((rec.get('private'), rec['display_name'], rec.get('hub_sha')), (named, title, None))
                    self.assertEqual(rec.get('made_of'), ['student/ds'] if private is None else None)
                    self.assertEqual(S.read_record(src), {'v': 1, 'repo_id': 'student/ds', 'display_name': 'Neu hier', 'private': False})
                    shutil.rmtree(src.parent)

    def test_the_moved_half_of_an_older_split_says_where_it_is_from(self):
        """Its journal names no origin. The new name was never online, so asking for that one would say nothing."""
        src, new = self._split_until_rename(2)
        j = S.read_json(S.journal_path(src))
        for record in j['records'].values():
            for key in ('private', 'made_of'):
                record.pop(key, None)
        S.write_json_atomic(S.journal_path(src), j)
        self._lesson(src)
        self.v3.settle_edit(src)
        self.assertEqual((_ids(new), self._says('ds_neu')), (['ds:0', 'ds:2'], (None, ['student/ds'])))

    def test_a_dataset_that_gets_a_name_stays_unknown_when_nobody_knows(self):
        """Not „private“: a crash would leave the student with a dataset that cannot be trained. It says whom to ask."""
        src = self.tmpdir / 'student' / 'ds'
        _make_backup(src, 4)
        self._by_an_older_release(src, ['x:0', 'y:0'], private=False)      # merged: its record is its own
        own = S.read_record(src)
        self.v3.settle_edit(src)
        self.assertEqual(self._says('ds_2'), (None, ['student/ds']))
        self.assertEqual(S.read_record(src), own)

    def test_a_name_as_long_as_a_name_may_be_gets_a_number_too(self):
        """One more character, and the dataset is on no page."""
        for length in (94, 95, 96):
            src = self.tmpdir / 'student' / ('n' * length)
            _write_tree(src, ['x:0'])
            _write_tree(Path(f'{src}.bak_edit'), ['ds:0'])
            _write_tree(src.with_name('n' * min(length, 94) + '_2'), ['somebody else'])
            self.v3.settle_edit(src)
            there = self._what_is_there(src)
            self.assertEqual(sorted(there.values()), [['ds:0'], ['somebody else'], ['x:0']])
            self.assertTrue(all(len(name) <= 96 for name in there), [len(name) for name in there])
            shutil.rmtree(src.parent)

    def test_the_name_of_a_dataset_that_is_invisible_is_not_free(self):
        """Its own edit had died between two renames, and only its backup is there. With another one in its place it would be
        that one's old copy, and go."""
        src = self.tmpdir / 'student' / 'ds'
        _write_tree(src, ['x:0'])
        _make_backup(src, 4)
        _write_tree(src.with_name('ds_2.bak_edit'), ['y:0'])
        for name in ('ds', 'ds_2'):
            self.v3.settle_edit(src.with_name(name))
        self.assertEqual(self._what_is_there(src), {'ds': ['x:0'], 'ds_2': ['y:0'], 'ds_3': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})

    def test_a_dataset_that_does_not_open_keeps_its_record(self):
        """The note is damaged too, so nobody knows whose it is. Its state online is not cut away on a guess."""
        src, new = self._split_until_rename(2)
        S.write_json_atomic(S.journal_path(src), {'new': str(new)})
        old = {'v': 1, 'repo_id': 'student/ds', 'hub_sha': 'a' * 40, 'files': {'data/chunk-000/file-000.parquet': 'before'}}
        S.write_record(src, old)
        ENGINE.unreadable = {'ds'}
        self.v3.recover_split(src)
        self.assertEqual(S.read_record(src), old)
        self.assertEqual((_ids(src), _ids(new)), (['ds:1', 'ds:3'], ['ds:0', 'ds:2']))

    def test_the_only_place_of_a_take_is_no_litter(self):
        """A split died before its last rename, and the student split again under another name: the second one took the first
        one's note, and the start threw the build of the moved ones away (N1). It asks everybody beside it, backups too."""
        ns = self.tmpdir / 'student'
        whole = {'ds': ['a'], 'other': ['b']}
        for beside, half, there in (
                (whole, False, {**whole, 'new': ['m', 'n']}), ({**whole, 'd': ['m', 'z']}, False, {**whole, 'd': ['m', 'z'], 'new': ['m', 'n']}),
                ({**whole, 'd': ['m']}, False, None),                   # a merge of d and one that he deleted since
                ({**whole, 'd': ['m', 'z'], 'e': ['n', 'z']}, False, None),
                ({**whole, 'd.bak_edit': ['m', 'n', 'z']}, False, None),
                (whole, True, None), ({**whole, 'new': ['x']}, False, None)):
            with self.subTest(beside=beside, half=half):
                for name, ids in beside.items():
                    _write_tree(ns / name, ids)
                _write_tree(ns / 'new.tmp_edit', ['m', 'n'])
                ENGINE.half = {'new.tmp_edit'} if half else set()
                H = self.v3._load_sibling('data_processing', 'hub_sync')
                H.recover(ns / 'new', keep_builds=True)
                self.assertTrue((ns / 'new.tmp_edit').exists(), 'a split is not decided')
                H.recover(ns / 'new')
                self.assertFalse((ns / 'new.tmp_edit').exists())
                self.assertEqual({p.name: _ids(p) for p in ns.iterdir() if p.is_dir()}, there or beside)
                shutil.rmtree(ns)

    def test_an_unfinished_build_of_our_own_is_litter(self):
        """It dies in minutes, not between two names: the takes stand where they come from, and one that the student deletes
        since came back with it (V4). It says so itself, for as long as that is true."""
        ns, H = self.tmpdir / 'student', self.v3._load_sibling('data_processing', 'hub_sync')
        _write_tree(ns / 'ds', ['a'])
        _write_tree(ns / 'new.tmp_edit', ['m', 'n'])
        S.unfinished_path(ns / 'new.tmp_edit').touch()
        H.recover(ns / 'new', keep_builds=True)
        self.assertTrue(S.unfinished_path(ns / 'new.tmp_edit').exists(), 'a split is not decided')
        H.recover(ns / 'new')
        self.assertEqual(sorted(p.name for p in ns.iterdir()), ['ds'])
        shutil.rmtree(ns)
        seen, real = [], Path.rename

        def rename(path, target):
            seen.append([p.name for p in path.parent.glob('*.unfinished')])
            return real(path, target)
        src = _make_v3_tree(ns / 'ds', 4)
        for edit, whose in ((lambda: self.v3.split_episodes_v3(str(src), [0], str(ns / 'new')), []),
                            (lambda: self.v3.delete_episodes_v3(str(src), [0]), ['ds.tmp_edit.unfinished']),
                            (lambda: self.v3.merge_datasets_v3([str(src), str(ns / 'new')], str(ns / 'm')), ['m.tmp_edit.unfinished'])):
            seen.clear()
            with mock.patch.object(Path, 'rename', rename):
                edit()
            self.assertTrue(seen and all(names == whose for names in seen), (whose, seen))
            self.assertEqual(list(ns.glob('*.unfinished')), [])
        with mock.patch.object(ENGINE, 'on_assemble', mock.Mock(side_effect=OSError(28, 'No space left on device'))):
            with self.assertRaises(self.v3.DataEditError):
                self.v3.delete_episodes_v3(str(src), [0])
        self.assertEqual(list(ns.glob('*.unfinished')), [])

    def test_the_only_place_of_a_take_may_be_a_private_one(self):
        """Nobody knows whose it was."""
        H = self.v3._load_sibling('data_processing', 'hub_sync')
        for beside, says in (((False, True), (True, None)), ((False, None), (None, ['student/d1', 'student/new'])),
                             ((False, False), (None, ['student/new'])), ((), (None, ['student/new']))):
            with self.subTest(beside=beside):
                for n, private in enumerate(beside):
                    self._dataset_that_says(f'd{n}', private)
                _write_tree(self.tmpdir / 'student' / 'new.tmp_edit', ['m', 'n'])
                H.recover(self.tmpdir / 'student' / 'new')
                self.assertEqual(self._says('new'), says)
                shutil.rmtree(self.tmpdir / 'student')

    def test_a_backup_of_which_everything_stands_gets_no_name(self):
        """After the failed split x lacked two takes, the student loaded the online version, and that had them all (N2)."""
        for since, there in ((['ds:0', 'ds:1', 'ds:2', 'ds:3', 'ds:4'], {}), (['ds:0', 'ds:1', 'ds:2'], {'ds_neu': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})):
            for renames in (1, 2):
                src, new = self._split_until_rename(renames)
                for stale in (src, Path(f'{src}.tmp_edit')):
                    shutil.rmtree(stale, ignore_errors=True)
                _write_tree(src, since)
                self.v3.settle_edit(src)
                self.assertEqual(self._what_is_there(src), {'ds': since, **there})
                shutil.rmtree(src.parent)

    def test_an_old_copy_beside_a_download_that_was_cut_off_goes(self):
        """The swap begins with a whole build. Half of one says that nobody had touched the dataset."""
        src = self.tmpdir / 'student' / 'ds'
        for half in ({'ds.tmp_sync'}, {'ds.tmp_sync', 'ds.bak_sync'}):
            _write_tree(src, ['x:0'])
            _write_tree(Path(f'{src}.bak_sync'), ['ds:0'])
            _write_tree(Path(f'{src}.tmp_sync'), ['x:0', 'x:1'])
            ENGINE.half = half
            self.v3.settle_edit(src)
            self.assertEqual(self._what_is_there(src), {'ds': ['x:0']})
            shutil.rmtree(src.parent)

    def test_a_backup_that_was_put_back_keeps_its_own_record(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_backup(src, 4)
        own = {'v': 1, 'repo_id': 'student/ds', 'display_name': 'vorher'}
        S.write_record(src, own)
        S.write_json_atomic(S.record_next_path(src), {'record': {**own, 'display_name': 'nachher'}, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
        self.v3.settle_edit(src)
        self.assertEqual((S.read_record(src), S.record_next_path(src).exists()), (own, False))

    def test_the_numbers_of_the_private_takes_go_with_them(self):
        """Which takes were recorded with „Privat“ and are in no repository: an edit gives them other numbers."""
        ns, ED = self.tmpdir / 'student', self.v3

        def dataset(name, ids, **record):
            _write_tree(ns / name, ids)
            S.write_record(ns / name, {'v': 1, 'repo_id': f'student/{name}', **record})
            return str(ns / name)

        def private(name):
            rec = S.read_record(ns / name)
            return rec.get('private'), [t for n, t in enumerate(_ids(ns / name)) if n in S.private_takes(rec, range(9))]
        note = {'private': False, 'hub_sha': 'a' * 40, 'private_here': {'takes': [1], 'from': 3}}
        ds = dataset('ds', list('abcde'), **note)
        ED.delete_episodes_v3(ds, [0])
        self.assertEqual((_ids(ns / 'ds'), private('ds')), (list('bcde'), (False, list('bde'))))
        ED.split_episodes_v3(ds, [0, 1], str(ns / 'new'))
        self.assertEqual((private('ds'), private('new')), ((False, list('de')), (False, ['b'])))
        ED.split_episodes_v3(ds, [0], str(ns / 'own'))
        ED.delete_episodes_v3(str(ns / 'new'), [0])
        self.assertEqual((private('own'), private('new')), ((False, ['d']), (False, [])), 'the private one is gone')
        # a new dataset has no repository yet: every take of a private one is one of them, wherever that one is
        other, mine = dataset('other', ['x', 'e'], private=False), dataset('mine', ['m'], private=True, hub_sha='b' * 40)
        ED.merge_datasets_v3([other, mine, ds], str(ns / 'all'))
        self.assertEqual((_ids(ns / 'all'), private('all')), (['x', 'e', 'm'], (True, ['e', 'm'])),
                         'the public twin of a private take stays, so it is private')
        ED.delete_episodes_v3(str(ns / 'all'), [1, 2])
        self.assertEqual(private('all'), (True, []), 'none is left, though the dataset stays as it is called')
        # called private and never online: all of them, without a note
        ED.delete_episodes_v3(dataset('old', ['o', 'p'], private=True), [0])
        self.assertEqual((private('old'), 'private_here' in S.read_record(ns / 'old')), ((True, ['p']), False))
        # „Beide behalten“: what is online already is not only here
        both = dataset('both', list('abc'), **{**note, 'private_here': {'takes': [1, 2]}})
        _write_tree(ns / 'both.tmp_keep', ['a', 'c', 'z'])
        ED.union_episodes_v3(both, str(ns / 'both.tmp_keep'), None, hub_sha='d' * 40, hub_trees={}, hub_private=False)
        self.assertEqual((sorted(_ids(ns / 'both')), private('both')), (list('abcz'), (False, ['b'])))
        # „Reparieren“ leaves some out
        gaps = types.SimpleNamespace(episodes=[{'episode_index': 0}, {'episode_index': 2}, {'episode_index': 4}])
        self.assertEqual(ED._private_in(gaps, {'private_here': {'takes': [2]}}), {1}, 'by its number, not by its place')
        self.assertEqual(ED._private_in(gaps, {'private_here': {'from': 3}}), {2})

    def test_an_edit_of_a_dataset_whose_record_says_nothing_forgets_no_private_take(self):
        ns = self.tmpdir / 'student'
        edits = {'delete': (lambda ds: self.v3.delete_episodes_v3(ds, [0]), {'ds': 2}),
                 'split': (lambda ds: self.v3.split_episodes_v3(ds, [0], str(ns / 'new')), {'ds': 2, 'new': 1}),
                 'merge': (lambda ds: self.v3.merge_datasets_v3([str(_write_tree(ns / 'b', ['x'])), ds], str(ns / 'm')), {'m': 3}),
                 'both': (lambda ds: self.v3.union_episodes_v3(ds, str(_write_tree(ns / 'ds.tmp_keep', ['z'])), None, hub_sha='d' * 40,
                                                                hub_trees={}, hub_private=False), {'ds': 3}),
                 'a damage is noted': (lambda ds: S.update_record(ds, 'student/ds', damaged='f' * 64), {'ds': 3})}
        for name, (edit, private) in edits.items():
            for said in ('{"v": 1, "repo_', '{"v": 1, "repo_id": "student/another"}'):
                with self.subTest(edit=name, said=said):
                    ds = _write_tree(ns / 'ds', ['a', 'b', 'c'])
                    S.record_path(ds).write_text(said, encoding='utf-8')
                    edit(str(ds))
                    self.assertEqual({n: len(S.private_takes(S.read_record(ns / n), range(len(_ids(ns / n))))) for n in private}, private)
                    shutil.rmtree(ns)

    def test_a_split_that_is_undone_after_its_record_was_written_names_all(self):
        """The backup with all takes comes back under the record of the rest, whose numbers are other ones."""
        for note, after in (({'takes': [1]}, {'from': 0}), (None, None)):
            with self.subTest(note=note):
                src = _write_tree(self.tmpdir / 'student' / 'ds', [f'ds:{i}' for i in range(4)], marker='ORIGINAL')
                S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'private': False, **({'private_here': note} if note else {})})
                src, new = self._split_until_rename(2)
                S.write_record(src, S.read_json(S.journal_path(src))['records']['path'])
                shutil.rmtree(f'{new}.tmp_edit')
                self.v3.recover_split(src)
                rec = S.read_record(src)
                self.assertEqual((_ids(src), rec.get('private_here'), 'files' in rec), ([f'ds:{i}' for i in range(4)], after, False))
                shutil.rmtree(src.parent)

    def test_a_backup_that_comes_back_hides_nothing(self):
        """The numbers were another content's: then all of them count as private."""
        for note in ({'takes': [0]}, {'from': 1}):
            src = self.tmpdir / 'student' / 'ds'
            _write_tree(src, ['a'])
            S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'private': False, 'private_here': note})
            self.assertEqual(S.made_of((S.read_record(src), src)), {'private': False, 'private_here': {'from': 0}})
        self.assertEqual(S.made_of(({'private': False, 'private_here': {'takes': []}}, src)), {'private': False})

    def test_an_upload_since_keeps_its_record(self):
        src, new = self._split_until_rename(3)
        since = {**S.read_json(S.journal_path(src))['records']['path'], 'hub_sha': 'c' * 40, 'synced_at': 'later'}
        S.write_record(src, since)
        self.assertEqual(self.v3.recover_split(src), 'forward')
        self.assertEqual(S.read_record(src), since)

    def test_half_a_backup_of_an_older_edit_gets_no_name(self):
        for half in (False, True):
            src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
            _make_backup(src, 4)
            S.write_json_atomic(S.record_next_path(src), {'record': None, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
            _write_tree(Path(f'{src}.tmp_edit'), ['ds:1'])                # the next one died before its first rename
            ENGINE.half = {'ds.bak_edit'} if half else set()
            self.v3.settle_edit(src)
            self.assertEqual(self._what_is_there(src), {'ds': ['ds:0', 'ds:1', 'ds:2']})
            shutil.rmtree(src.parent)

    def test_a_damaged_note_hides_no_episode(self):
        """Nobody writes such a one. The recovery failed at every start, and what the split held stayed out of sight."""
        def damaged(j, how):
            if how == 'no records':
                del j['records']
            elif how == 'the records a list':
                j['records'] = [1]
            elif how == 'the hashes a list':
                j['records']['path']['files'] = []
            elif how == 'a record a number':
                j['records']['new'] = 7
            elif how == 'no new name':
                del j['new']
            else:
                j['new'] = 5
        for renames in (1, 2):
            for how in ('no records', 'the records a list', 'the hashes a list', 'a record a number', 'no new name', 'the new name a number'):
                with self.subTest(how, renames=renames):
                    src, new = self._split_until_rename(renames)
                    j = S.read_json(S.journal_path(src))
                    damaged(j, how)
                    S.write_json_atomic(S.journal_path(src), j)
                    self.assertEqual(self.v3.recover_split(src), 'back')
                    shutil.rmtree(f'{new}.tmp_edit', ignore_errors=True)
                    self.assertEqual(self._what_is_there(src), {'ds': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})
                    shutil.rmtree(src.parent)

    def test_an_undo_that_was_cut_off_is_done_again(self):
        for died in ('in the removal', 'between the renames'):              # as releases to 2.41.14 did it, and now
            with self.subTest(died):
                src, new = self._split_until_rename(2)
                if died == 'in the removal':
                    shutil.rmtree(src / 'data')
                else:
                    src.rename(f'{src}.trash_edit')
                self.assertEqual(self.v3.recover_split(src), 'back')
                self.assertEqual({k: v for k, v in self._what_is_there(src).items() if 'trash' not in k},
                                 {'ds': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})
                shutil.rmtree(src.parent)

    def test_an_undo_takes_nothing_away_under_the_datasets_name(self):
        src, new = self._split_until_rename(2)
        real, removed = shutil.rmtree, []
        with mock.patch.object(shutil, 'rmtree', lambda path, *a, **k: (removed.append(Path(path).name), real(path, *a, **k))):
            self.v3.recover_split(src)
        self.assertIn('ds.trash_edit', removed)
        self.assertNotIn('ds', removed)

    def test_no_record_vouches_for_files_that_went(self):
        """The upload's gate believes it, and refused the dataset for good as „changed on disk“."""
        for since in ('the records written, then the new one deleted', 'an edit'):
            with self.subTest(since):
                src, new = self._split_until_rename(3)
                if since == 'an edit':
                    shutil.rmtree(f'{src}.bak_edit')
                    _write_tree(src, ['ds:3'])
                    S.write_record(src, {'v': 1, 'repo_id': S.folder_id(src), 'files': _files(src)})
                else:
                    S.write_record(src, S.read_json(S.journal_path(src))['records']['path'])
                    shutil.rmtree(new)
                self.v3.recover_split(src)
                self.assertEqual(self._what_is_there(src)['ds'], ['ds:3'] if since == 'an edit' else ['ds:0', 'ds:1', 'ds:2', 'ds:3'])
                shutil.rmtree(src.parent)

    def test_the_moved_episodes_outlive_a_later_edit_that_died_too(self):
        """It had cleared the backup away before it built, and only the split's own build has them."""
        for its_build in (False, True):
            src, new = self._split_until_rename(2)
            shutil.rmtree(f'{src}.bak_edit')
            if its_build:
                _write_tree(Path(f'{src}.tmp_edit'), ['ds:3'])
            self.v3.recover_split(src)
            self.assertEqual(self._what_is_there(src), {'ds': ['ds:1', 'ds:3'], 'ds_neu': ['ds:0', 'ds:2']})
            shutil.rmtree(src.parent)

    def test_a_split_that_had_not_begun_leaves_the_dataset_alone(self):
        src, new = self._split_until_rename(0)
        self.assertEqual(self.v3.recover_split(src), 'back')
        self.assertEqual(self._what_is_there(src), {'ds': ['ds:0', 'ds:1', 'ds:2', 'ds:3']})

    def test_a_backup_that_cannot_lose_its_name_stays_whole(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        bak = _make_backup(src, 4)
        H, rename = self.v3._load_sibling('data_processing', 'hub_sync'), Path.rename

        def refused(path, target):
            if str(target).endswith('.trash_edit'):
                raise OSError(30, 'Read-only file system')
            return rename(path, target)
        with mock.patch.object(Path, 'rename', refused):
            H.recover(src)
        self.assertEqual((len(_ids(src)), len(_ids(bak))), (3, 4))
        H.recover(src)
        self.assertEqual([p.name for p in src.parent.iterdir()], ['ds'])

    def test_a_swap_that_was_cut_off_is_undone_before_the_next_edit(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3, marker='ORIGINAL')
        src.rename(f'{src}.bak_edit')
        with self.assertRaises(self.v3.DataEditError) as e:
            self.v3.delete_episodes_v3(str(src), [0])
        self.assertEqual((e.exception.code, _ids(src)), ('stale', ['ds:0', 'ds:1', 'ds:2']))

    def _with_a_backup(self, refusals):
        """A dataset of 4 takes beside the backup of an older edit, which loses its name only after so many refusals. And
        what was removed under the name of a backup."""
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 4)
        _make_backup(src, 2, marker='OLDER')
        rename, rmtree, under_its_name = Path.rename, shutil.rmtree, []

        def renamed(path, target):
            if str(target).endswith('.trash_edit') and refusals:
                raise refusals.pop()
            return rename(path, target)

        def removed(path, *a, **k):
            if str(path).endswith('.bak_edit') and Path(path).exists():
                under_its_name.append(str(path))
            return rmtree(path, *a, **k)
        for patch in (mock.patch.object(Path, 'rename', renamed), mock.patch('shutil.rmtree', removed)):
            patch.start()
            self.addCleanup(patch.stop)
        return src, under_its_name

    def test_a_split_is_never_undone_to_the_backup_of_an_older_edit(self):
        refusals = [OSError(5, 'Input/output error')] * 9
        src, _ = self._with_a_backup(refusals)
        with self.assertRaises(self.v3.DataEditError) as e:
            self.v3.split_episodes_v3(str(src), [0], str(src.with_name('neu')))
        self.assertEqual(str(e.exception), T.RUN_EDIT_FAILED_DE)
        self.assertEqual((_ids(src), src.with_name('neu').exists()), (['ds:0', 'ds:1', 'ds:2', 'ds:3'], False))
        refusals.clear()
        self.assertEqual(self.v3.split_episodes_v3(str(src), [0], str(src.with_name('neu'))), (3, 1))
        self.assertFalse(Path(f'{src}.bak_edit').exists())

    def test_a_stale_backup_loses_its_name_first_as_well(self):
        src, under_its_name = self._with_a_backup([OSError(5, 'Input/output error')])          # the settling was refused
        self.assertEqual(self.v3.split_episodes_v3(str(src), [0], str(src.with_name('neu'))), (3, 1))
        self.assertEqual(under_its_name, [])

    def test_a_name_whose_build_may_be_the_other_half_is_taken(self):
        src, new = self._split_until_rename(2)
        other = _make_v3_tree(self.tmpdir / 'student' / 'other', 3)
        third = _make_v3_tree(self.tmpdir / 'anna' / 'third', 2)
        for edit in (lambda out: self.v3.split_episodes_v3(str(other), [0], str(out)),
                     lambda out: self.v3.merge_datasets_v3([str(other), str(third)], str(out))):
            with self.assertRaises(self.v3.DataEditError) as e:
                edit(new)
            self.assertEqual(e.exception.code, 'exists')
        self.assertEqual(self.v3.recover_split(src), 'back')
        _make_v3_tree(Path(f'{new}.tmp_edit'), 1)                          # with no split undecided it is anybody's leftover
        self.assertEqual(self.v3.merge_datasets_v3([str(other), str(third)], str(new)), (5, 0))

    # -- nothing old goes before the new is on the disk (T-M2, 2026-12-24) ---------------

    def _watched(self):
        """A model of the disk: what was flushed since it was written, and which folder's names since the last rename. Every
        time an old copy is removed, everything of the datasets beside it must be there."""
        flushed, names, removed, wrong = {}, {}, [], []
        sync, rename, rmtree = os.fsync, os.rename, shutil.rmtree

        def fsync(fd):
            sync(fd)
            st = os.fstat(fd)
            flushed[st.st_ino] = (st.st_size, st.st_mtime_ns)
            names[st.st_ino] = True

        def renamed(old, new, **k):
            rename(old, new, **k)
            names[os.stat(Path(new).parent).st_ino] = False

        def removes(path, *a, **k):
            path = Path(path)
            if path.name.endswith(('.bak_edit', '.bak_sync')) and path.exists():
                wrong.append('a backup loses its files under its own name')
            if path.name.endswith('.trash_edit') and path.exists():
                removed.append(path.name)
                if not names.get(os.stat(path.parent).st_ino):
                    wrong.append(f'the names in {path.parent.name}')
                for new in (p for p in path.parent.iterdir() if p.is_dir() and p.name in self.swapped):
                    for there in (new, *new.rglob('*')):
                        st = there.stat()
                        if not (names.get(st.st_ino) if there.is_dir() else flushed.get(st.st_ino) == (st.st_size, st.st_mtime_ns)):
                            wrong.append(there.relative_to(path.parent).as_posix())
            return rmtree(path, *a, **k)
        stack = contextlib.ExitStack()
        for patch in (mock.patch('os.fsync', fsync), mock.patch('os.rename', renamed), mock.patch('shutil.rmtree', removes)):
            stack.enter_context(patch)
        return stack, removed, wrong

    def test_no_edit_removes_an_old_copy_before_the_new_one_is_on_the_disk(self):
        """A power cut half a minute after „repariert“ took the whole dataset: 42 of 42 times (2026-12-24)."""
        def repair(src):
            ENGINE.broken.add('ds')
            ENGINE.salvage_keep['ds'] = 3
            self.v3.repair_dataset_v3(str(src))

        def cut_off(src):
            """Of a release that did not wait for the disk: the split is done, and the start finishes it."""
            self.v3.recover_split(src)

        def cut_off_and_gone_on(src):
            self._lesson(src)
            self.v3.recover_split(src)

        def swapped_by_an_older_release(src):
            _make_backup(src, 4)
            H = self.v3._load_sibling('data_processing', 'hub_sync')
            S.write_json_atomic(S.record_next_path(src), {'record': None, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
            H.recover(src)
        for name, edit in {
                'delete': lambda src: self.v3.delete_episodes_v3(str(src), [0]), 'repair': repair,
                'split': lambda src: self.v3.split_episodes_v3(str(src), [0], str(src.with_name('neu'))),
                'union': lambda src: self.v3.union_episodes_v3(str(src), str(_make_v3_tree(src.with_name('ds.tmp_keep'), 2)), None),
                'split, cut off': cut_off, 'split, gone on': cut_off_and_gone_on, 'swap, cut off': swapped_by_an_older_release}.items():
            with self.subTest(edit=name):
                ENGINE.reset()
                renames = {cut_off: 3, cut_off_and_gone_on: 2}.get(edit)
                src = self._split_until_rename(renames)[0] if renames else _make_v3_tree(self.tmpdir / 'student' / 'ds', 4)
                self.swapped = ('ds', 'neu', 'ds_neu')
                watched, removed, wrong = self._watched()
                with watched:
                    edit(src)
                self.assertEqual((removed, wrong), (['ds.trash_edit'], []))
                shutil.rmtree(self.tmpdir / 'student')

    def test_a_disk_that_does_not_take_the_new_copy_keeps_the_old_one(self):
        for edit in (lambda src: self.v3.delete_episodes_v3(str(src), [0]),
                     lambda src: self.v3.split_episodes_v3(str(src), [0], str(src.with_name('neu')))):
            src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3, marker='ORIGINAL')
            before = {p.relative_to(src): p.read_bytes() for p in src.rglob('*') if p.is_file()}
            with mock.patch('os.fsync', side_effect=OSError(5, 'Input/output error')), self.assertRaises(self.v3.DataEditError):
                edit(src)
            self.assertEqual({p.relative_to(src): p.read_bytes() for p in src.rglob('*') if p.is_file()}, before)
            self.assertEqual([p.name for p in src.parent.iterdir()], ['ds'])
            shutil.rmtree(src.parent)

    def test_the_page_hears_of_every_file_that_is_flushed(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        said = []
        self.v3.delete_episodes_v3(str(src), [0], progress=lambda *p: said.append(p))
        self.assertEqual([p for p in said if p[0] == 'swap'], [('swap', 0, 1), *(('swap', n, 6) for n in range(1, 7)), ('swap', 1, 1)])

    # -- union: the three-way plan ----------------------------------------------------

    def test_both_kept_is_as_private_as_the_online_one(self):
        for here, online, both in ((False, True, True), (None, True, True), (True, False, True), (None, False, False),
                                   (False, False, False), (None, None, None), (False, None, False)):
            with self.subTest(here=here, online=online):
                loc, hub, _ = self._union_fixture(False)
                S.update_record(loc, 'student/ds', private=here)
                self.v3.union_episodes_v3(str(loc), str(hub), None, hub_sha='d' * 40, hub_trees={'data': 't1'}, hub_private=online)
                self.assertIs(S.read_record(loc).get('private'), both)
                shutil.rmtree(loc.parent)

    def _union_fixture(self, with_base=True):
        loc = _write_tree(self.tmpdir / 'student' / 'ds', ['a', 'c', 'l1'])
        hub = _write_tree(self.tmpdir / 'student' / 'ds.tmp_keep', ['a', 'b', 'c', 'd', 'h1'])
        base = _write_tree(self.tmpdir / 'student' / 'ds.tmp_base', ['a', 'b', 'c', 'd']) if with_base else None
        S.write_record(loc, {'v': 1, 'repo_id': 'student/ds', 'hub_sha': 'c' * 40, 'display_name': 'Würfel',
                             'private': True})
        return loc, hub, base

    def test_union_parts_are_exactly_plan_keep_both(self):
        for with_base in (True, False):
            with self.subTest(with_base=with_base):
                ENGINE.reset()
                loc, hub, base = self._union_fixture(with_base)
                lid, hid = _ids(loc), _ids(hub)
                bid = _ids(base) if base else None
                hub_digest = S.meta_digest(hub)
                plan = S.plan_keep_both(lid, hid, bid)
                res = self.v3.union_episodes_v3(str(loc), str(hub), str(base) if base else None,
                                                hub_sha='d' * 40, hub_trees={'data': 't1'})
                call = ENGINE.assemble_calls[0]
                want = [(str(loc if side == 'L' else hub), i) for side, i in plan]
                self.assertEqual(call['parts'], want)
                self.assertEqual(_ids(loc), [(lid if s == 'L' else hid)[i] for s, i in plan])
                self.assertEqual(res['three_way'], with_base)
                rec = S.read_record(loc)
                self.assertEqual((rec['hub_sha'], rec['hub_trees'], rec['local_digest']),
                                 ('d' * 40, {'data': 't1'}, hub_digest), 'the HUB copy\'s record')
                self.assertEqual(rec['files'], _files(loc))
                self.assertEqual((rec['display_name'], rec['private']), ('Würfel', True))
                self.assertFalse(hub.exists())
                self.assertFalse((self.tmpdir / 'student' / 'ds.tmp_base').exists())
                shutil.rmtree(loc.parent)
        # with the base: deleted here stays deleted (b, d), added on either side kept
        self.assertEqual(S.plan_keep_both(['a', 'c', 'l1'], ['a', 'b', 'c', 'd', 'h1'], ['a', 'b', 'c', 'd']),
                         [('L', 0), ('L', 1), ('L', 2), ('H', 4)])

    # -- repair (F1, 2026-12-11) -------------------------------------------------------

    def _crashed(self, n=5, keep=3):
        """A dataset with the crash marker and an encoder temp folder a hard end
        left; integrity() refuses it, salvage() proves its first ``keep``."""
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', n, marker='ORIGINAL')
        S.session_marker_path(src).write_text('{}')
        stray = src / 'tmpab12cd_9'
        stray.mkdir()
        (stray / 'observation.images.gripper_streaming.mp4').write_text('x')
        ENGINE.broken.add('ds')
        ENGINE.salvage_keep['ds'] = keep
        return src

    def _untouched(self, src, ids):
        self.assertTrue((src / 'ORIGINAL').exists())
        self.assertEqual(_ids(src), ids)
        self.assertTrue(S.session_marker_path(src).exists())
        self.assertTrue((src / 'tmpab12cd_9').exists())
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())
        self.assertFalse((src.parent / 'ds.bak_edit').exists())

    def test_repair_of_an_intact_dataset_only_clears_the_marker_and_the_temp_folders(self):
        src = self._crashed()
        ENGINE.broken.clear()
        files = _files(src)
        S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'damaged': S.meta_digest(src)})
        self.assertEqual(self.v3.repair_dataset_v3(str(src)),
                         {'intact': True, 'rebuilt': False, 'kept': 5, 'lost': 0, 'left_out': []})
        self.assertFalse(S.is_damaged(S.read_record(src), S.meta_digest(src)), 'and it is no longer called damaged')
        self.assertEqual(ENGINE.assemble_calls, [])
        self.assertEqual(_files(src), files)
        self.assertTrue((src / 'ORIGINAL').exists())
        self.assertFalse(S.session_marker_path(src).exists())
        self.assertFalse((src / 'tmpab12cd_9').exists())

    def test_repair_rebuilds_a_broken_dataset_from_its_readable_prefix(self):
        src = self._crashed(n=5, keep=3)
        S.write_record(src, {'v': 1, 'repo_id': 'student/ds', 'hub_sha': 'a' * 40, 'display_name': 'Würfel'})
        progress = []
        out = self.v3.repair_dataset_v3(str(src), progress=lambda *a: progress.append(a))
        self.assertEqual(out, {'intact': False, 'rebuilt': True, 'kept': 3, 'lost': 2, 'left_out': [4, 5]})
        call = ENGINE.assemble_calls[0]
        self.assertEqual(call['out'], src.parent / 'ds.tmp_edit')
        self.assertEqual(call['repo_id'], 'student/ds')
        self.assertEqual([e for _, e in call['parts']], [0, 1, 2])
        self.assertEqual(_ids(src), ['ds:0', 'ds:1', 'ds:2'])
        self.assertFalse((src / 'ORIGINAL').exists(), 'the old tree goes, its temp folders with it')
        self.assertFalse((src / 'tmpab12cd_9').exists())
        self.assertFalse(S.session_marker_path(src).exists())
        self.assertFalse((src.parent / 'ds.tmp_edit').exists())
        self.assertFalse((src.parent / 'ds.bak_edit').exists())
        rec = S.read_record(src)
        self.assertEqual(rec['files'], _files(src))
        self.assertEqual((rec['hub_sha'], rec['display_name']), ('a' * 40, 'Würfel'))
        self.assertEqual({p[0] for p in progress}, {'prepare', 'copy', 'verify', 'swap'})

    def test_repair_refuses_what_it_cannot_prove_and_touches_nothing(self):
        src = self._crashed()
        for code, said in (('broken', T.REPAIR_IMPOSSIBLE_DE), ('unaligned', T.REPAIR_UNALIGNED_DE)):
            ENGINE.unsalvageable['ds'] = code
            with self.assertRaises(self.v3.DataEditError) as ctx:
                self.v3.repair_dataset_v3(str(src))
            self.assertEqual((str(ctx.exception), ctx.exception.code), (said, code))
            self.assertEqual(ENGINE.assemble_calls, [])
            self._untouched(src, [f'ds:{i}' for i in range(5)])

    def test_a_take_whose_copy_does_not_decode_is_left_out_like_the_others(self):
        src = self._crashed(n=5, keep=4)
        ENGINE.undecodable['ds.tmp_edit'] = {1}
        self.assertEqual(self.v3.repair_dataset_v3(str(src)),
                         {'intact': False, 'rebuilt': True, 'kept': 3, 'lost': 2, 'left_out': [2, 5]})
        self.assertEqual(_ids(src), ['ds:0', 'ds:2', 'ds:3'])

    def test_when_no_copy_decodes_nothing_is_touched(self):
        src = self._crashed(n=3, keep=3)
        ENGINE.undecodable['ds.tmp_edit'] = {0, 1, 2}
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.repair_dataset_v3(str(src))
        self.assertEqual(str(ctx.exception), T.VERIFY_FAILED_DE)
        self._untouched(src, ['ds:0', 'ds:1', 'ds:2'])

    def test_the_note_of_the_dead_session_decides_before_any_judgement(self):
        """The gate says „damaged“ all the same (an old take): nothing is judged, nothing copied (2026-12-23)."""
        journal = self.v3._load_sibling('data_processing', 'save_journal')
        for settled, lost in ((journal.WHOLE, []), (journal.KEPT, []), (journal.UNDONE, [6])):
            src = self._crashed()
            for rebuild in (True, False):
                S.session_marker_path(src).write_text('{}')
                with mock.patch.object(journal, 'settle', lambda dataset: settled):
                    self.assertEqual(self.v3.repair_dataset_v3(str(src), rebuild=rebuild),
                                     {'intact': True, 'rebuilt': False, 'kept': 5, 'lost': len(lost), 'left_out': lost})
                self.assertFalse(S.session_marker_path(src).exists())
                self.assertFalse((src / 'tmpab12cd_9').exists())
            self.assertEqual(ENGINE.assemble_calls, [])
            shutil.rmtree(src.parent)

    def test_a_repair_whose_result_does_not_verify_keeps_the_dataset_as_it_was(self):
        src = self._crashed()
        ENGINE.verify_fail.add('ds.tmp_edit')
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.repair_dataset_v3(str(src))
        self.assertEqual((str(ctx.exception), ctx.exception.code), (T.VERIFY_FAILED_DE, 'verify_failed'))
        self._untouched(src, [f'ds:{i}' for i in range(5)])

    def test_a_dataset_this_pc_cannot_check_is_not_rebuilt(self):
        # A rebuild would end in the same loader, and could keep less than there is.
        src = self._crashed()
        ENGINE.not_checked['ds'] = True
        for rebuild in (True, False):
            with self.assertRaises(_NotChecked):
                self.v3.repair_dataset_v3(str(src), rebuild=rebuild)
        self.assertEqual(ENGINE.assemble_calls, [])
        self._untouched(src, [f'ds:{i}' for i in range(5)])

    def test_what_lerobot_alone_refuses_is_built_again(self):
        # Nobody knows why: the takes are proven one by one, and the result by LeRobot.
        src = self._crashed(n=5, keep=5)
        ENGINE.not_checked['ds'] = False
        self.assertFalse(self.v3.repair_dataset_v3(str(src), rebuild=False)['intact'])
        self._untouched(src, [f'ds:{i}' for i in range(5)])
        self.assertEqual(self.v3.repair_dataset_v3(str(src)),
                         {'intact': False, 'rebuilt': True, 'kept': 5, 'lost': 0, 'left_out': []})

    def test_an_edit_that_finds_the_dataset_broken_offers_its_repair(self):
        # „… du kannst ihn ganz löschen“ was all a student read (2026-12-23).
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 5)
        other = _make_v3_tree(self.tmpdir / 'student' / 'other', 5)
        delete = lambda: self.v3.delete_episodes_v3(str(src), [0])                                          # noqa: E731
        split = lambda: self.v3.split_episodes_v3(str(src), [0], str(src.with_name('new')))                 # noqa: E731
        merge = lambda: self.v3.merge_datasets_v3([str(other), str(src)], str(src.with_name('both')))       # noqa: E731
        for damage, edits in ((ENGINE.unreadable, (delete, split, merge)), (ENGINE.one_short, (delete, split))):
            damage.add('ds')
            for edit in edits:
                with self.assertRaises(self.v3.DataEditError) as ctx:
                    edit()
                self.assertEqual((str(ctx.exception), ctx.exception.code), (T.LAYOUT_DE, 'layout'))
                self.assertTrue(S.is_damaged(S.read_record(src), S.meta_digest(src)))
                self.assertFalse(S.is_damaged(S.read_record(other), S.meta_digest(other)))
                self.assertFalse(S.session_marker_path(src).exists(), 'nothing is locked')
                S.update_record(src, 'student/ds', damaged=None)
            damage.clear()

    def test_an_edit_that_cannot_copy_a_take_says_whether_it_is_damaged(self):
        # „… nicht an den Episodengrenzen geschnitten … trainieren kannst du ihn trotzdem“ about a video two frames short.
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 5)

        def cannot(out, parts):
            raise _SurgeryError('unaligned', 'fake')
        ENGINE.on_assemble = cannot
        for code, said in (('layout', T.LAYOUT_DE), ('unaligned', T.UNALIGNED_DE)):
            ENGINE.damaged['ds'] = {3: code}
            with self.assertRaises(self.v3.DataEditError) as ctx:
                self.v3.delete_episodes_v3(str(src), [0])
            self.assertEqual((str(ctx.exception), ctx.exception.code), (said, code))
            self.assertEqual(S.is_damaged(S.read_record(src), S.meta_digest(src)), code == 'layout')
            S.update_record(src, 'student/ds', damaged=None)

    def test_the_boot_judgement_never_rebuilds(self):
        src = self._crashed()
        self.assertEqual(self.v3.repair_dataset_v3(str(src), rebuild=False),
                         {'intact': False, 'rebuilt': False, 'kept': None, 'lost': None, 'left_out': None})
        self.assertEqual(ENGINE.assemble_calls, [])
        self._untouched(src, [f'ds:{i}' for i in range(5)])
        ENGINE.broken.clear()
        self.assertEqual(self.v3.repair_dataset_v3(str(src), rebuild=False),
                         {'intact': True, 'rebuilt': False, 'kept': 5, 'lost': 0, 'left_out': []})
        self.assertFalse(S.session_marker_path(src).exists())
        self.assertFalse((src / 'tmpab12cd_9').exists())

    def test_repair_of_a_missing_dataset_is_german(self):
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.repair_dataset_v3(str(self.tmpdir / 'student' / 'nope'))
        self.assertEqual(ctx.exception.code, 'not_found')
        self.assertIn('nicht gefunden', str(ctx.exception))

    # -- fences ----------------------------------------------------------------------

    def test_no_dataset_tools_and_no_module_level_engine_import(self):
        src = V3_PATH.read_text(encoding='utf-8')
        tree = ast.parse(src)
        banned = {'dataset_tools', '_copy_and_reindex_videos', '_force_recorder_vcodec'}
        for node in ast.walk(tree):
            names = set()
            if isinstance(node, ast.Import):
                names = {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names = {node.module or ''} | {a.name for a in node.names}
            elif isinstance(node, ast.Name):
                names = {node.id}
            elif isinstance(node, ast.Attribute):
                names = {node.attr}
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = {node.name}
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in [
                    n.body[0].value for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                    and isinstance(n.body[0], ast.Expr)]:
                names = {node.value}
            self.assertFalse({n.split('.')[-1] for n in names} & banned, ast.dump(node)[:200])
        body = tree.body[1:] if (tree.body and isinstance(tree.body[0], ast.Expr)
                                 and isinstance(tree.body[0].value, ast.Constant)) else tree.body
        for node in body:
            text = ast.unparse(node)
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.Expr)):
                self.assertNotIn('v3_surgery', text, 'v3_surgery is imported inside functions only (A18)')
                self.assertNotIn('lerobot', text)


# ---- callback routing ---------------------------------------------------------

class _FakeLogger:
    def error(self, *_a, **_k):
        pass

    def info(self, *_a, **_k):
        pass

    def warning(self, *_a, **_k):
        pass


class _FakeNode:
    def get_logger(self):
        return _FakeLogger()


class _FakeLegacyEditor:
    calls = []

    def merge_datasets(self, paths, output):
        _FakeLegacyEditor.calls.append(('merge', list(paths), output))

    def delete_episode(self, path, idx):
        _FakeLegacyEditor.calls.append(('delete_one', path, idx))

    def delete_episodes_batch(self, path, indices):
        _FakeLegacyEditor.calls.append(('delete_batch', path, list(indices)))


class _EditRequest:
    def __init__(self, mode, merge_list=(), delete_path='', episodes=(), output_path=''):
        self.mode = mode
        self.merge_dataset_list = list(merge_list)
        self.delete_dataset_path = delete_path
        self.delete_episode_num = list(episodes)
        self.output_path = output_path
        self.upload_huggingface = False


class _EditResponse:
    def __init__(self):
        self.success = False
        self.message = ''


def _install_ros_stubs():
    placeholder = type('_Placeholder', (), {})

    class _EditDatasetRequest:
        MERGE = 0
        DELETE = 1

    class _EditDataset:
        Request = _EditDatasetRequest

    _stub('geometry_msgs')
    _stub('geometry_msgs.msg', Twist=placeholder)
    _stub('nav_msgs')
    _stub('nav_msgs.msg', Odometry=placeholder)
    _stub('physical_ai_interfaces')
    _stub('physical_ai_interfaces.msg', BrowserItem=placeholder, DatasetInfo=placeholder,
          TaskStatus=placeholder)
    _stub('physical_ai_interfaces.srv', BrowseFile=placeholder, EditDataset=_EditDataset,
          GetDatasetInfo=placeholder, GetImageTopicList=placeholder)
    _stub('rclpy')
    _stub('rclpy.node', Node=placeholder)
    _stub('rclpy.qos',
          DurabilityPolicy=types.SimpleNamespace(TRANSIENT_LOCAL=1, VOLATILE=2),
          HistoryPolicy=types.SimpleNamespace(KEEP_LAST=1),
          QoSProfile=lambda **kw: kw,
          ReliabilityPolicy=types.SimpleNamespace(RELIABLE=1, BEST_EFFORT=2))
    _stub('rosbag_recorder')
    _stub('rosbag_recorder.srv', SendCommand=placeholder)
    _stub('sensor_msgs')
    _stub('sensor_msgs.msg', CompressedImage=placeholder, JointState=placeholder)
    _stub('std_msgs')
    _stub('std_msgs.msg', Empty=placeholder, String=placeholder)
    _stub('trajectory_msgs')
    _stub('trajectory_msgs.msg', JointTrajectory=placeholder)
    _stub('physical_ai_server.communication')
    _stub('physical_ai_server.communication.multi_subscriber', MultiSubscriber=placeholder)
    _stub('physical_ai_server.data_processing.data_editor', DataEditor=_FakeLegacyEditor)
    _stub('physical_ai_server.utils')
    _stub('physical_ai_server.utils.file_browse_utils', FileBrowseUtils=placeholder)
    _stub('physical_ai_server.utils.parameter_utils',
          parse_topic_list=lambda *a, **k: [],
          parse_topic_list_with_names=lambda *a, **k: {})
    return _EditDataset


class DatasetEditCallbackRoutingTest(_Base):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.EditDataset = _install_ros_stubs()
        cls.worker = _load_worker_module()
        canonical = 'physical_ai_server.communication.communicator'
        spec = importlib.util.spec_from_file_location(canonical, str(COMMUNICATOR_PATH))
        module = importlib.util.module_from_spec(spec)
        sys.modules[canonical] = module
        spec.loader.exec_module(module)
        cls.communicator_mod = module

    def setUp(self):
        super().setUp()
        dp = _load_dataset_paths_module()
        original_root = dp.dataset_root
        dp.dataset_root = lambda: self.tmpdir
        self.addCleanup(setattr, dp, 'dataset_root', original_root)
        comm_cls = self.communicator_mod.Communicator
        self.comm = comm_cls.__new__(comm_cls)
        self.comm.node = _FakeNode()
        self.comm.data_editor = _FakeLegacyEditor()
        self.comm._edit_lock = threading.Lock()
        self.comm._edit_use_subprocess = False
        self.comm._edit_timeout_s = 3600
        _FakeLegacyEditor.calls = []

    def _call(self, request):
        return self.communicator_mod.Communicator.dataset_edit_callback(self.comm, request, _EditResponse())

    def test_with_a_daten_service_the_edit_is_its_job(self):
        calls = []

        class _Daten:
            def run_edit_blocking(self, payload):
                calls.append(payload)
                return {'success': False, 'message': 'Deutsch', 'code': 'busy_record'}
        self.comm.node.daten = _Daten()
        try:
            resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path='/x/y', episodes=[2]))
        finally:
            del self.comm.node.daten
        self.assertEqual((resp.success, resp.message), (False, 'Deutsch'))
        self.assertEqual(calls, [{'mode': 'delete', 'merge_dataset_list': [], 'delete_dataset_path': '/x/y',
                                  'delete_episode_num': [2], 'output_path': ''}])
        self.assertEqual(ENGINE.assemble_calls, [])

    def test_v3_delete_routes_to_the_engine(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src), episodes=[1]))
        self.assertTrue(resp.success, resp.message)
        self.assertEqual(len(ENGINE.assemble_calls), 1, 'the v3 path is used')
        self.assertEqual(_FakeLegacyEditor.calls, [])

    def test_v21_delete_routes_to_legacy_path(self):
        src = self.tmpdir / 'student' / 'ds21'
        _make_v21_tree(src, 3)
        resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src), episodes=[1]))
        self.assertTrue(resp.success, resp.message)
        self.assertEqual(ENGINE.assemble_calls, [])
        self.assertEqual(_FakeLegacyEditor.calls, [('delete_one', str(src), 1)])

    def test_empty_delete_selection_is_german(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src), episodes=[]))
        self.assertFalse(resp.success)
        self.assertIn('Keine Episoden', resp.message)

    def test_mixed_version_merge_rejected_german(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a3', 2)
        b = self.tmpdir / 'student' / 'b21'
        _make_v21_tree(b, 2)
        resp = self._call(_EditRequest(self.EditDataset.Request.MERGE, merge_list=[str(a), str(b)],
                                       output_path=str(self.tmpdir / 'out')))
        self.assertFalse(resp.success)
        self.assertIn('unterschiedliche', resp.message)
        self.assertEqual(ENGINE.assemble_calls, [])
        self.assertEqual(_FakeLegacyEditor.calls, [])

    def test_v3_merge_routes_to_the_engine_and_v21_merge_to_legacy(self):
        a = _make_v3_tree(self.tmpdir / 'student' / 'a', 2)
        b = _make_v3_tree(self.tmpdir / 'student' / 'b', 1)
        resp = self._call(_EditRequest(self.EditDataset.Request.MERGE, merge_list=[str(a), str(b)],
                                       output_path=str(self.tmpdir / 'student' / 'merged')))
        self.assertTrue(resp.success, resp.message)
        self.assertEqual(len(ENGINE.assemble_calls), 1)
        self.assertEqual(_FakeLegacyEditor.calls, [])
        c, d = self.tmpdir / 'student' / 'c21', self.tmpdir / 'student' / 'd21'
        _make_v21_tree(c, 1)
        _make_v21_tree(d, 1)
        resp = self._call(_EditRequest(self.EditDataset.Request.MERGE, merge_list=[str(c), str(d)],
                                       output_path=str(self.tmpdir / 'out21')))
        self.assertTrue(resp.success, resp.message)
        self.assertEqual(len(ENGINE.assemble_calls), 1, 'no new v3 merge call')
        self.assertEqual(_FakeLegacyEditor.calls, [('merge', [str(c), str(d)], str(self.tmpdir / 'out21'))])

    def test_dataediterror_maps_to_german_response(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src), episodes=[0, 1, 2]))
        self.assertFalse(resp.success)
        self.assertIn('Alle Episoden', resp.message)
        self.assertNotIn('Error:', resp.message)

    def test_v3_corrupt_info_delete_routes_to_v3_not_legacy(self):
        src = self.tmpdir / 'student' / 'ds'
        _make_corrupt_info_tree(src, 3)
        before = (src / 'meta' / 'info.json').read_text()
        for episodes in ([1], [1, 2]):
            _FakeLegacyEditor.calls = []
            resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src),
                                           episodes=episodes))
            self.assertFalse(resp.success)
            self.assertIn('beschädigt', resp.message)
            self.assertNotIn('Error:', resp.message)
            self.assertEqual(_FakeLegacyEditor.calls, [])
            self.assertEqual(ENGINE.assemble_calls, [])
        self.assertEqual((src / 'meta' / 'info.json').read_text(), before)

    def test_an_unexpected_error_answers_german_never_the_exception(self):
        src = _make_v3_tree(self.tmpdir / 'student' / 'ds', 3)
        with mock.patch.object(self.worker, 'run_edit', side_effect=ValueError('secret detail')):
            resp = self._call(_EditRequest(self.EditDataset.Request.DELETE, delete_path=str(src), episodes=[1]))
        self.assertFalse(resp.success)
        self.assertEqual(resp.message, T.RUN_EDIT_FAILED_DE)


if __name__ == '__main__':
    unittest.main()
