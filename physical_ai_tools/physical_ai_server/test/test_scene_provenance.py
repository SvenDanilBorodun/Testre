"""Scene-camera provenance (D58): the pure module, the eighth merge check and the
library field.

``scene_provenance`` (stdlib only): the reader confines and bounds
(``dataset_profile``: ``legacy`` without a stamp, ``tower_v1`` with a valid one,
None for anything it cannot judge), the writer keeps the key order and writes
its temp file in the dataset ROOT (never under ``meta/``), the resume rule
refuses only two known, different profiles, and a provider's answer is checked.
The FRAMING (2.41.14, P8): ``framing_of`` reads the recorded window off a
``profile_id`` through ``FRAMING_TEMPLATES`` at every JPEG quality;
``framing_refused`` refuses only two known, different framings (Windows' q 80
and the Pi's q 95 of one window are one framing), and ``dataset_profile_id``
reads the stamp's id by ``dataset_profile``'s rules.

With pyarrow/PyAV (CI's python-tests and the image): ``v3_surgery.check_compatible``
judges ``scene_camera`` as its eighth check, only with two or more sources; two
stampless sources pass it, so ``.github/scripts/daten_smoke.py``'s
``stats_check_false`` predicate holds unchanged; and every local library entry
names its dataset's profile.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from ntfs_like import NtfsLike, WindowsOpen
from physical_ai_server import scene_provenance as P
from physical_ai_server.utils import platform_compat as PC

STAMP = 'meta/edubotics_scene_camera.json'
TOWER = {'v': 1, 'scene_camera_profile': 'tower_v1', 'profile_id': '3efca10f3a05', 'platform': 'windows'}
# The two framings' ids (scene_split.profile_id): 2.41.12's 1280x960 window and 2.41.14's 1440x1080 window, whose
# stage 2 is INTER_LINEAR (owner decision Q1, 2026-12-21); its INTER_AREA ids (never shipped) are the same framing.
OLD_W, OLD_PI = '3efca10f3a05', '8b7f72cb250c'
NEW_W, NEW_PI = '9ea91e4e21e0', '2596ef50c5e3'
AREA_W, AREA_PI = '1c54ab754981', '6fd28036e598'
NEW_TOWER = {**TOWER, 'profile_id': NEW_W}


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
    assert P.STAMP_RELPATH == STAMP
    assert P.PROFILES == ('legacy', 'tower_v1')
    assert P.PROFILE_TOPIC == '/edubotics/scene_camera_profile'
    assert P.LEGACY_PROVIDER() == {'profile': 'legacy', 'profile_id': None, 'platform': None}


def test_the_module_is_stdlib_only_and_imports_no_package():
    tree = ast.parse(Path(P.__file__).read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or '']
            for name in names:
                # 2.41.14: hashlib (the framing table) and functools (its cache), both stdlib
                assert name.split('.')[0] in ('__future__', 'functools', 'hashlib', 'json', 'os', 'pathlib',
                                              're', 'stat'), name


# ── the reader ────────────────────────────────────────────────────────────────

def test_no_stamp_is_legacy(tmp_path):
    assert P.dataset_profile(_dataset(tmp_path / 'ds')) == 'legacy'
    assert P.read_stamp(tmp_path / 'ds') is None


def test_a_valid_stamp_is_tower(tmp_path):
    root = _dataset(tmp_path / 'ds')
    _stamp(root, TOWER)
    assert P.dataset_profile(root) == 'tower_v1'
    assert P.read_stamp(root) == TOWER
    _stamp(root, {**TOWER, 'profile_id': None, 'platform': None})
    assert P.dataset_profile(root) == 'tower_v1'


@pytest.mark.parametrize('what,value', [
    ('malformed json', b'{"v": 1, "scene_camera_profile": '),
    ('not utf-8', b'\xff\xfe{}'),
    ('not an object', b'["tower_v1"]'),
    ('unknown v', {**TOWER, 'v': 2}),
    ('v as text', {**TOWER, 'v': '1'}),
    ('v as bool', {**TOWER, 'v': True}),
    ('unknown value', {**TOWER, 'scene_camera_profile': 'tower_v2'}),
    ('profile as a list', {**TOWER, 'scene_camera_profile': ['tower_v1']}),
    ('a bad profile id', {**TOWER, 'profile_id': '3EFCA10F3A05'}),
    ('a profile id with a trailing newline', {**TOWER, 'profile_id': '3efca10f3a05\n'}),
    ('an unknown platform', {**TOWER, 'platform': 'mac'}),
    ('a missing key', {k: v for k, v in TOWER.items() if k != 'platform'}),
    ('an extra key', {**TOWER, 'extra': 1}),
    ('nested too deep', b'[' * 2000 + b']' * 2000),
])
def test_an_unreadable_stamp_is_unknown(tmp_path, what, value):
    root = _dataset(tmp_path / 'ds')
    _stamp(root, value)
    assert P.dataset_profile(root) is None, what


def test_a_stamp_above_the_bound_is_unknown(tmp_path):
    root = _dataset(tmp_path / 'ds')
    _stamp(root, json.dumps({**TOWER}).encode('utf-8') + b' ' * 4096)
    assert P.dataset_profile(root) is None
    _stamp(root, json.dumps(TOWER).encode('utf-8').ljust(4096, b' '))   # exactly at the bound
    assert P.dataset_profile(root) == 'tower_v1'


def test_a_symlinked_stamp_is_unknown(tmp_path):
    root = _dataset(tmp_path / 'ds')
    target = tmp_path / 'elsewhere.json'
    target.write_text(json.dumps(TOWER), encoding='utf-8')
    (root / STAMP).symlink_to(target)
    assert P.dataset_profile(root) is None


def test_a_stamp_that_is_a_directory_is_unknown(tmp_path):
    root = _dataset(tmp_path / 'ds')
    (root / STAMP).mkdir()
    assert P.dataset_profile(root) is None


def test_a_meta_folder_outside_the_dataset_is_unknown(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'edubotics_scene_camera.json').write_text(json.dumps(TOWER), encoding='utf-8')
    root = tmp_path / 'ds'
    root.mkdir()
    (root / 'meta').symlink_to(outside, target_is_directory=True)
    assert P.dataset_profile(root) is None
    with pytest.raises(ValueError):
        P.write_stamp(root, None, None)
    assert sorted(p.name for p in outside.iterdir()) == ['edubotics_scene_camera.json']


# ── the writer ────────────────────────────────────────────────────────────────

def test_the_writer_keeps_the_key_order_compact(tmp_path):
    root = _dataset(tmp_path / 'ds')
    P.write_stamp(root, '3efca10f3a05', 'windows')
    data = (root / STAMP).read_bytes()
    assert data == b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"3efca10f3a05","platform":"windows"}'
    assert list(json.loads(data)) == ['v', 'scene_camera_profile', 'profile_id', 'platform']
    assert len(data) <= 512
    assert P.dataset_profile(root) == 'tower_v1'
    P.write_stamp(root, None, None)
    assert (root / STAMP).read_bytes() == \
        b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":null,"platform":null}'
    assert not (root / '.edubotics_scene_camera.json.tmp').exists()


@pytest.mark.parametrize('profile_id,platform', [
    ('3EFCA10F3A05', 'pi'), ('3efca10f3a05\n', 'pi'), ('x', None), (None, 'mac'), (12, None)])
def test_the_writer_refuses_values_outside_the_schema(tmp_path, profile_id, platform):
    root = _dataset(tmp_path / 'ds')
    before = _tree(root)
    with pytest.raises(ValueError):
        P.write_stamp(root, profile_id, platform)
    assert _tree(root) == before


def test_the_temp_file_lives_in_the_root_and_is_fsynced(tmp_path, monkeypatch):
    root = _dataset(tmp_path / 'ds')
    seen = {}
    real_replace, real_fsync = os.replace, os.fsync
    synced = []

    def replace(src, dst):
        seen['src'], seen['dst'] = Path(src), Path(dst)
        seen['meta_files'] = sorted(p.name for p in (root / 'meta').iterdir())
        seen['tmp_bytes'] = Path(src).read_bytes()
        seen['synced_before'] = len(synced)
        return real_replace(src, dst)

    def fsync(fd):
        synced.append(fd)
        return real_fsync(fd)
    monkeypatch.setattr(P.os, 'replace', replace)
    monkeypatch.setattr(P.os, 'fsync', fsync)
    P.write_stamp(root, '8b7f72cb250c', 'pi')
    assert seen['src'] == root / '.edubotics_scene_camera.json.tmp'
    assert seen['dst'] == root / STAMP
    assert seen['meta_files'] == ['info.json'], 'nothing under meta/ before the rename'
    assert json.loads(seen['tmp_bytes'])['profile_id'] == '8b7f72cb250c'
    assert seen['synced_before'] == 1, 'the file is fsynced before the rename'
    assert len(synced) == (1 if os.name == 'nt' else 2), 'and the directory after it, where it can be opened'


def test_a_crash_before_the_rename_leaves_nothing_the_upload_or_the_digest_sees(tmp_path, monkeypatch):
    root = _dataset(tmp_path / 'ds')
    before = _tree(root)

    def crash(src, dst):
        # what a power cut at this instant leaves: the temp file in the ROOT only
        assert sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()) == \
            ['.edubotics_scene_camera.json.tmp', 'meta/info.json']
        raise OSError('power cut')
    monkeypatch.setattr(P.os, 'replace', crash)
    with pytest.raises(OSError):
        P.write_stamp(root, None, 'windows')
    assert _tree(root) == before, 'no partial stamp, the temp file removed'


def test_write_stamp_on_a_platform_without_directory_fsync(tmp_path, monkeypatch):
    """C5-05: on Windows every Start of a new dataset failed here, after the stamp was written."""
    root, copy = _dataset(tmp_path / 'ds'), _dataset(tmp_path / 'copy')
    opened = WindowsOpen(monkeypatch)
    P.write_stamp(root, '3efca10f3a05', 'windows')
    assert P.dataset_profile(root) == 'tower_v1' and P.copy_stamp([root], copy) and P.read_stamp(copy)
    assert opened.text == [], 'opened without O_BINARY'


def test_on_windows_a_held_stamp_is_an_error_and_never_unknown(tmp_path, monkeypatch):
    """„Unknown“ refuses nothing: two scene cameras would end up in one dataset."""
    root = _dataset(tmp_path / 'ds')
    P.write_stamp(root, '3efca10f3a05', 'windows')
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    for read in (P.dataset_profile, P.dataset_profile_id):
        with NtfsLike(shut=[root / P.STAMP_RELPATH]), pytest.raises(PermissionError):
            read(root, PC.unreadable)
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', False)
    for read in (P.dataset_profile, P.dataset_profile_id):
        with NtfsLike(shut=[root / P.STAMP_RELPATH]):
            assert read(root, PC.unreadable) is None, 'POSIX reads tolerantly, as before'
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    assert P.dataset_profile(root) == 'tower_v1' and P.dataset_profile(_dataset(tmp_path / 'other')) == 'legacy'
    (root / P.STAMP_RELPATH).write_text('{', encoding='utf-8')
    assert P.dataset_profile(root) is None, 'a damaged one is still unknown'


# ── the resume rule and the provider ──────────────────────────────────────────

@pytest.mark.parametrize('dataset,live,refused', [
    ('legacy', 'tower_v1', True), ('tower_v1', 'legacy', True),
    ('legacy', 'legacy', False), ('tower_v1', 'tower_v1', False),
    (None, 'tower_v1', False), (None, 'legacy', False), ('legacy', None, False), ('tower_v1', None, False),
    (None, None, False), ('tower_v2', 'legacy', False),
])
def test_resume_is_refused_only_on_proof(dataset, live, refused):
    assert P.resume_refused(dataset, live) is refused


def _raises():
    raise RuntimeError('no statement yet')


@pytest.mark.parametrize('provider,expected', [
    (None, None),
    (_raises, None),
    (lambda: None, None),
    (lambda: 'tower_v1', None),
    (lambda: {'profile': 'tower_v2', 'profile_id': None, 'platform': None}, None),
    (lambda: {'profile': 'tower_v1', 'profile_id': 'NOT-HEX', 'platform': None}, None),
    (lambda: {'profile': 'tower_v1', 'profile_id': '3efca10f3a05\n', 'platform': 'pi'}, None),
    (lambda: {'profile': 'tower_v1', 'profile_id': None, 'platform': 'mac'}, None),
    (lambda: {'profile': None, 'profile_id': None, 'platform': None}, None),
    (lambda: {'profile': 'legacy', 'profile_id': None, 'platform': None}, 'legacy'),
    (lambda: {'profile': 'tower_v1', 'profile_id': '3efca10f3a05', 'platform': 'windows'}, 'tower_v1'),
])
def test_a_provider_answer_is_checked(provider, expected):
    answer = P.live_profile(provider)
    assert answer['profile'] == expected
    assert set(answer) == {'profile', 'profile_id', 'platform'}
    if expected is None:
        assert answer == {'profile': None, 'profile_id': None, 'platform': None}


def test_the_legacy_provider_reads_legacy():
    assert P.live_profile(P.LEGACY_PROVIDER) == {'profile': 'legacy', 'profile_id': None, 'platform': None}


# ── the copies (Daten's outputs) ─────────────────────────────────────────────

def test_one_source_is_copied_byte_for_byte_whatever_it_says(tmp_path):
    src, dst = _dataset(tmp_path / 'src'), _dataset(tmp_path / 'dst')
    later = b'{"v": 2, "scene_camera_profile": "tower_v2", "lens": "wide"}\n'
    _stamp(src, later)
    assert P.copy_stamp_bytes(src, dst) is True
    assert (dst / STAMP).read_bytes() == later
    assert P.copy_stamp([src], _dataset(tmp_path / 'dst2')) is True
    assert (tmp_path / 'dst2' / STAMP).read_bytes() == later


def test_a_stampless_source_copies_nothing(tmp_path):
    src, dst = _dataset(tmp_path / 'src'), _dataset(tmp_path / 'dst')
    before = _tree(dst)
    assert P.copy_stamp_bytes(src, dst) is False
    assert P.copy_stamp([src], dst) is False
    assert _tree(dst) == before


def test_a_symlinked_source_stamp_is_never_followed(tmp_path):
    src, dst = _dataset(tmp_path / 'src'), _dataset(tmp_path / 'dst')
    secret = tmp_path / 'secret.txt'
    secret.write_text('not yours', encoding='utf-8')
    (src / STAMP).symlink_to(secret)
    with pytest.raises(ValueError):
        P.copy_stamp_bytes(src, dst)
    assert not (dst / STAMP).exists()


def test_several_sources_carry_their_common_stamp(tmp_path):
    a, b, c = (_dataset(tmp_path / n) for n in ('a', 'b', 'c'))
    _stamp(a, TOWER)
    _stamp(b, {**TOWER, 'profile_id': '8b7f72cb250c', 'platform': 'pi'})
    _stamp(c, TOWER)
    out = _dataset(tmp_path / 'out')
    assert P.copy_stamp([a, c], out) is True
    assert P.read_stamp(out) == TOWER
    out2 = _dataset(tmp_path / 'out2')
    assert P.copy_stamp([a, b], out2) is True
    # one known framing at two qualities (Windows q 80, the Pi q 95): the first source's id keeps the framing
    # (2.41.14 fix round, verify m7); the platform they do not share stays null
    assert P.read_stamp(out2) == {**TOWER, 'profile_id': OLD_W, 'platform': None}


def test_several_legacy_sources_carry_no_stamp(tmp_path):
    a, b, out = (_dataset(tmp_path / n) for n in ('a', 'b', 'out'))
    assert P.copy_stamp([a, b], out) is False
    assert not (out / STAMP).exists()


@pytest.mark.parametrize('second', [None, b'{broken'])
def test_several_sources_that_differ_are_refused(tmp_path, second):
    a, b, out = (_dataset(tmp_path / n) for n in ('a', 'b', 'out'))
    _stamp(a, TOWER)
    if second is not None:
        _stamp(b, second)
    with pytest.raises(ValueError):
        P.copy_stamp([a, b], out)
    assert not (out / STAMP).exists()


# ── the framing (2.41.14, P8) ─────────────────────────────────────────────────

def test_the_framing_templates():
    assert P.FRAMING_TEMPLATES == (
        ('w1280x960+320+60',
         'tower_v1|1920x1080@30|MJPG|window=320,60,1280,960|out=640x480|reduce=half_decode_crop|q={q}'),
        ('w1440x1080+300+0',
         'tower_v1|1920x1080@30|MJPG|window=300,0,1440,1080|out=640x480|reduce=half_crop_area|q={q}'),
        ('w1440x1080+300+0',
         'tower_v1|1920x1080@30|MJPG|window=300,0,1440,1080|out=640x480|reduce=half_crop_linear|q={q}'),
    )
    templates = [t for _, t in P.FRAMING_TEMPLATES]
    assert len(set(templates)) == len(templates)
    # one window is one framing: its two stage-2 reductions share the name
    assert [n for n, _ in P.FRAMING_TEMPLATES] == ['w1280x960+320+60', 'w1440x1080+300+0', 'w1440x1080+300+0']


def test_area_and_linear_of_one_window_are_one_framing():
    """The research's WP-2 test (2026-12-21): the linear id names the 1440x1080 framing, its area id is the same
    framing (never refused against it), and 2.41.12's window is another one."""
    assert P.framing_of('9ea91e4e21e0') == 'w1440x1080+300+0'
    assert P.framing_of('2596ef50c5e3') == 'w1440x1080+300+0'
    assert P.framing_refused('1c54ab754981', '9ea91e4e21e0') is False
    assert P.framing_refused('6fd28036e598', '2596ef50c5e3') is False
    assert P.framing_refused('3efca10f3a05', '9ea91e4e21e0') is True
    assert P.framing_refused('8b7f72cb250c', '2596ef50c5e3') is True


@pytest.mark.parametrize('profile_id,framing', [
    (OLD_W, 'w1280x960+320+60'), (OLD_PI, 'w1280x960+320+60'),
    (NEW_W, 'w1440x1080+300+0'), (NEW_PI, 'w1440x1080+300+0'),
    (AREA_W, 'w1440x1080+300+0'), (AREA_PI, 'w1440x1080+300+0'),
    (None, None), ('', None), ('3EFCA10F3A05', None), (OLD_W + '\n', None), (OLD_W[:-1], None),
    (12, None), (b'3efca10f3a05', None),
    ('000000000000', None),            # 12 hex no template produces
])
def test_framing_of(profile_id, framing):
    assert P.framing_of(profile_id) == framing


def test_every_quality_of_every_template_is_known():
    import hashlib
    for name, template in P.FRAMING_TEMPLATES:
        for q in range(1, 101):
            pid = hashlib.sha256(template.format(q=q).encode('utf-8')).hexdigest()[:12]
            assert P.framing_of(pid) == name, (name, q)


@pytest.mark.parametrize('dataset_id,live_id,refused', [
    (OLD_W, NEW_W, True), (OLD_PI, NEW_PI, True), (OLD_W, NEW_PI, True), (NEW_W, OLD_W, True),
    (OLD_W, OLD_PI, False), (NEW_W, NEW_PI, False), (NEW_PI, NEW_W, False), (NEW_W, NEW_W, False),
    (AREA_W, NEW_W, False), (NEW_PI, AREA_W, False), (AREA_PI, NEW_PI, False), (OLD_W, AREA_W, True),
    (None, NEW_W, False), (OLD_W, None, False), (None, None, False),
    ('000000000000', NEW_W, False), (OLD_W, '000000000000', False), ('bad', NEW_W, False),
])
def test_the_framing_is_refused_only_on_proof(dataset_id, live_id, refused):
    assert P.framing_refused(dataset_id, live_id) is refused


def test_the_dataset_profile_id_follows_the_readers_rules(tmp_path):
    root = _dataset(tmp_path / 'ds')
    assert P.dataset_profile_id(root) is None                         # no stamp
    _stamp(root, NEW_TOWER)
    assert P.dataset_profile_id(root) == NEW_W
    _stamp(root, {**TOWER, 'profile_id': None})
    assert P.dataset_profile_id(root) is None                         # a null id
    _stamp(root, {**TOWER, 'v': 2})
    assert P.dataset_profile_id(root) is None                         # unreadable
    _stamp(root, b'{' + b' ' * P.STAMP_MAX_BYTES + b'}')
    assert P.dataset_profile_id(root) is None                         # above the bound
    (root / STAMP).unlink()
    target = tmp_path / 'elsewhere.json'
    target.write_text(json.dumps(NEW_TOWER), encoding='utf-8')
    os.symlink(target, root / STAMP)
    assert P.dataset_profile_id(root) is None                         # a symlink is never followed


def test_several_sources_of_two_framings_are_refused(tmp_path):
    a, b, out = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b'), _dataset(tmp_path / 'out')
    _stamp(a, TOWER)
    _stamp(b, NEW_TOWER)
    with pytest.raises(ValueError):
        P.copy_stamp([a, b], out)
    assert not (out / STAMP).exists()


@pytest.mark.parametrize('first,second', [(NEW_W, NEW_PI), (NEW_PI, NEW_W), (OLD_W, OLD_PI), (OLD_PI, OLD_W)])
def test_several_sources_of_one_framing_at_two_qualities_keep_the_framing(tmp_path, first, second):
    """A Windows (q 80) and a Pi (q 95) dataset of one framing merge into a stamp that still names the framing: the
    first source's id (verify 2.41.14 m7; before, a null id lost the framing for every later judgement)."""
    a, b, out = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b'), _dataset(tmp_path / 'out')
    _stamp(a, {**TOWER, 'profile_id': first, 'platform': 'windows'})
    _stamp(b, {**TOWER, 'profile_id': second, 'platform': 'pi'})
    assert P.copy_stamp([a, b], out) is True
    assert json.loads((out / STAMP).read_bytes()) == {'v': 1, 'scene_camera_profile': 'tower_v1',
                                                      'profile_id': first, 'platform': None}
    assert P.framing_of(P.dataset_profile_id(out)) == P.framing_of(first) == P.framing_of(second)


@pytest.mark.parametrize('ids', [
    (NEW_W, NEW_PI, NEW_W),                       # three sources, one framing
    (NEW_PI, NEW_PI, NEW_W),
])
def test_three_sources_of_one_framing_keep_the_first_id(tmp_path, ids):
    roots = [_dataset(tmp_path / f's{i}') for i in range(len(ids))]
    for root, pid in zip(roots, ids):
        _stamp(root, {**TOWER, 'profile_id': pid})
    out = _dataset(tmp_path / 'out')
    assert P.copy_stamp(roots, out) is True
    assert P.read_stamp(out)['profile_id'] == ids[0]


@pytest.mark.parametrize('ids,kept', [
    ((NEW_W, None), NEW_W),                       # a known framing beside an unknown id keeps its framing
    ((None, NEW_W), NEW_W),
    ((NEW_W, '000000000000'), NEW_W),             # an id no template produces is an unknown one
    (('000000000000', NEW_PI), NEW_PI),
    ((None, NEW_PI, NEW_W), NEW_PI),              # three sources: the first known id
    ((OLD_W, None, OLD_PI), OLD_W),
    ((None, '000000000000', OLD_PI), OLD_PI),
])
def test_a_merge_with_an_unknown_id_keeps_the_one_known_framing(tmp_path, ids, kept):
    """verify 2.41.14 m9: a tower dataset gets a null id when recording starts before the camera state arrives, so a
    known framing merged with an unknown id is reachable. The merge keeps the one known framing's (first) id: every
    framing the merged dataset is later refused against under that id it is refused against under null too, and a
    null id passes everything, so a known id is never less safe (the set it allows is a subset)."""
    roots = [_dataset(tmp_path / f's{i}') for i in range(len(ids))]
    for root, pid in zip(roots, ids):
        _stamp(root, {**TOWER, 'profile_id': pid})
    out = _dataset(tmp_path / 'out')
    assert P.copy_stamp(roots, out) is True
    assert P.read_stamp(out)['profile_id'] == kept


@pytest.mark.parametrize('ids', [(None, None), ('000000000000', '0000000000ff'), (None, '000000000000', None)])
def test_a_merge_of_only_unknown_ids_keeps_a_null_id(tmp_path, ids):
    """Claim on proof: with no known framing among the sources the merged id stays null."""
    roots = [_dataset(tmp_path / f's{i}') for i in range(len(ids))]
    for root, pid in zip(roots, ids):
        _stamp(root, {**TOWER, 'profile_id': pid})
    out = _dataset(tmp_path / 'out')
    assert P.copy_stamp(roots, out) is True
    assert P.read_stamp(out)['profile_id'] is None


@pytest.mark.parametrize('known,other,same', [(NEW_W, OLD_W, NEW_PI), (OLD_PI, NEW_PI, OLD_W)])
def test_a_known_plus_unknown_merge_is_then_judged_by_its_known_framing(tmp_path, known, other, same):
    """After a merge of a known framing and an unknown id: a merge with the OTHER framing is refused, a resume under
    the other framing is refused, a resume under the same framing (another quality) is not."""
    a, b, merged = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b'), _dataset(tmp_path / 'merged')
    _stamp(a, {**TOWER, 'profile_id': None})
    _stamp(b, {**TOWER, 'profile_id': known})
    assert P.copy_stamp([a, b], merged) is True
    mid = P.dataset_profile_id(merged)
    assert P.framing_of(mid) == P.framing_of(known)
    c, out = _dataset(tmp_path / 'c'), _dataset(tmp_path / 'out')
    _stamp(c, {**TOWER, 'profile_id': other})
    with pytest.raises(ValueError):
        P.copy_stamp([merged, c], out)
    assert not (out / STAMP).exists()
    assert P.framing_refused(mid, other) is True
    assert P.framing_refused(mid, same) is False


@pytest.mark.parametrize('ids', [(OLD_W, None, NEW_W), (None, NEW_PI, OLD_PI), (NEW_W, '000000000000', OLD_W)])
def test_two_known_framings_beside_an_unknown_id_are_still_refused(tmp_path, ids):
    roots = [_dataset(tmp_path / f's{i}') for i in range(len(ids))]
    for root, pid in zip(roots, ids):
        _stamp(root, {**TOWER, 'profile_id': pid})
    out = _dataset(tmp_path / 'out')
    with pytest.raises(ValueError):
        P.copy_stamp(roots, out)
    assert not (out / STAMP).exists()


def test_a_merged_old_framing_dataset_is_then_refused_with_the_new_framing(tmp_path):
    """The scenario of verify m7: an old-framing Windows + Pi merge used to carry a null id, so it could later merge
    with a new-framing dataset ({None, new} passes) and a resume under the new window passed too. Now the merged stamp
    names the old framing, and both are refused."""
    a, b, merged = _dataset(tmp_path / 'a'), _dataset(tmp_path / 'b'), _dataset(tmp_path / 'merged')
    _stamp(a, {**TOWER, 'profile_id': OLD_W, 'platform': 'windows'})
    _stamp(b, {**TOWER, 'profile_id': OLD_PI, 'platform': 'pi'})
    assert P.copy_stamp([a, b], merged) is True
    assert P.framing_of(P.dataset_profile_id(merged)) == 'w1280x960+320+60'
    new = _dataset(tmp_path / 'new')
    _stamp(new, NEW_TOWER)
    out = _dataset(tmp_path / 'out')
    with pytest.raises(ValueError):
        P.copy_stamp([merged, new], out)
    assert not (out / STAMP).exists()
    assert P.framing_refused(P.dataset_profile_id(merged), NEW_W) is True       # the resume under the new window
    assert P.framing_refused(P.dataset_profile_id(merged), NEW_PI) is True
    assert P.framing_refused(P.dataset_profile_id(merged), OLD_PI) is False     # the same framing at the Pi's q


# ── the eighth merge check (needs pyarrow/PyAV) ──────────────────────────────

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


def test_check_compatible_has_nine_checks_with_scene_camera_and_record_rule(engine, tmp_path):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    pairs = V.check_compatible([V.Source(a), V.Source(b)])
    assert [cid for _, cid in pairs] == list(V.MERGE_CHECKS)
    assert V.MERGE_CHECKS == ('version', 'robot', 'fps', 'cameras', 'joints', 'video', 'stats', 'scene_camera', 'record_rule')
    assert all(ok for ok, _ in pairs), 'two stampless sources pass every check'


def test_one_source_is_never_refused_for_its_stamp(engine, tmp_path):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    for value in ({**TOWER, 'v': 2}, b'{broken', TOWER):
        _stamp(a, value)
        assert _checks(V, [a])['scene_camera'] is True, value


@pytest.mark.parametrize('stamp_a,stamp_b,ok', [
    (None, None, True),
    (TOWER, TOWER, True),
    (TOWER, {**TOWER, 'profile_id': '8b7f72cb250c', 'platform': 'pi'}, True),   # one view, Windows and Pi
    (TOWER, None, False),
    (None, TOWER, False),
    (TOWER, b'{broken', False),
    (None, b'{broken', False),
    (None, {**TOWER, 'v': 2}, False),
])
def test_two_sources_must_share_one_readable_profile(engine, tmp_path, stamp_a, stamp_b, ok):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    for root, value in ((a, stamp_a), (b, stamp_b)):
        if value is not None:
            _stamp(root, value)
    checks = _checks(V, [a, b])
    assert checks['scene_camera'] is ok
    assert all(v for c, v in checks.items() if c != 'scene_camera'), 'only the eighth check judges the stamp'


@pytest.mark.parametrize('id_a,id_b,ok', [
    (OLD_W, NEW_W, False),             # two framings of the tower camera
    (NEW_PI, OLD_PI, False),
    (OLD_W, OLD_PI, True),             # one framing, Windows and Pi (C15)
    (NEW_W, NEW_PI, True),
    (NEW_W, '000000000000', True),     # an id no template produces is never refused
    (NEW_W, None, True),               # nor a null one
])
def test_two_tower_sources_must_share_one_known_framing(engine, tmp_path, id_a, id_b, ok):
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    _stamp(a, {**TOWER, 'profile_id': id_a})
    _stamp(b, {**TOWER, 'profile_id': id_b})
    checks = _checks(V, [a, b])
    assert checks['scene_camera'] is ok
    assert all(v for c, v in checks.items() if c != 'scene_camera'), 'only the eighth check judges the stamp'


def test_a_merged_old_framing_source_and_a_new_framing_source_fail_the_merge_check(engine, tmp_path):
    """verify m7 at the merge check: the stamp copy_stamp writes for an old-framing Windows + Pi merge, beside a
    new-framing source, fails 'scene_camera' (with the null id it used to write, it passed)."""
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    merged = build(tmp_path / 'lena' / 'omx_f_merged', lengths=(20,))
    new = build(tmp_path / 'lena' / 'omx_f_new', lengths=(20,))
    _stamp(a, {**TOWER, 'profile_id': OLD_W, 'platform': 'windows'})
    _stamp(b, {**TOWER, 'profile_id': OLD_PI, 'platform': 'pi'})
    assert P.copy_stamp([a, b], merged) is True
    _stamp(new, NEW_TOWER)
    checks = _checks(V, [merged, new])
    assert checks['scene_camera'] is False
    assert all(v for c, v in checks.items() if c != 'scene_camera')
    _stamp(merged, {**TOWER, 'profile_id': None, 'platform': None})              # the stamp before the fix round
    assert _checks(V, [merged, new])['scene_camera'] is True


def test_assemble_refuses_two_framings_before_lerobot(engine, tmp_path, monkeypatch):
    import sys
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    _stamp(a, TOWER)
    _stamp(b, NEW_TOWER)
    monkeypatch.setitem(sys.modules, 'lerobot', None)
    with pytest.raises(V.SurgeryError) as e:
        V.assemble(tmp_path / 'out', [(V.Source(a), 0), (V.Source(b), 0)], 'lena/out')
    assert (e.value.code, e.value.detail) == ('incompatible', 'scene_camera')
    assert not (tmp_path / 'out').exists()


def test_assemble_refuses_two_different_scene_cameras_before_lerobot(engine, tmp_path, monkeypatch):
    import sys
    V, build = engine
    a = build(tmp_path / 'lena' / 'omx_f_a', lengths=(20,))
    b = build(tmp_path / 'lena' / 'omx_f_b', lengths=(20,))
    _stamp(a, TOWER)
    monkeypatch.setitem(sys.modules, 'lerobot', None)
    with pytest.raises(V.SurgeryError) as e:
        V.assemble(tmp_path / 'out', [(V.Source(a), 0), (V.Source(b), 0)], 'lena/out')
    assert (e.value.code, e.value.detail) == ('incompatible', 'scene_camera')
    assert not (tmp_path / 'out').exists()


def test_the_daten_smoke_stats_predicate_is_unchanged_by_the_eighth_check(engine, tmp_path):
    """`.github/scripts/daten_smoke.py::stats_refusal` reads check_compatible into a
    dict (line 374) and needs every check but `stats` to be true: two stampless
    sources read legacy == legacy, so no CI change is needed (§2 correction 44)."""
    V, build = engine
    base = build(tmp_path / 'lena' / 'omx_f_base', lengths=(20,))
    noq = build(tmp_path / 'lena' / 'omx_f_noq', lengths=(20,), stat_names=('min', 'max', 'mean', 'std', 'count'))
    checks = dict((c, ok) for ok, c in V.check_compatible([V.Source(base), V.Source(noq)]))
    assert 'scene_camera' in checks
    assert checks['stats'] is False and all(v for c, v in checks.items() if c != 'stats')


# ── the library field ─────────────────────────────────────────────────────────

def test_every_local_entry_names_its_scene_camera_profile(engine, tmp_path):
    V, build = engine
    from physical_ai_server.daten import library as L
    ns = tmp_path / 'lena-schmidt'
    build(ns / 'omx_f_legacy', lengths=(20,))
    _stamp(build(ns / 'omx_f_tower', lengths=(20,)), TOWER)
    _stamp(build(ns / 'omx_f_unread', lengths=(20,)), b'{broken')
    (ns / 'omx_f_noinfo' / 'meta').mkdir(parents=True)
    lib = L.Library(root=tmp_path, robot_type='omx_f', clip_tmp_dir=tmp_path / 'clips')
    profiles = {e['name']: e['scene_camera_profile'] for e in lib.scan(['lena-schmidt'])}
    assert profiles == {'omx_f_legacy': 'legacy', 'omx_f_tower': 'tower_v1', 'omx_f_unread': None,
                        'omx_f_noinfo': 'legacy'}
