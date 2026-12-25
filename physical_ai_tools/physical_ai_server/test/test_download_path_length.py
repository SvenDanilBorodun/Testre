# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A dataset is loaded into a folder of any length (Windows, where only an administrator lifts the limit of 259 characters).

The Hub's client writes a file under a long name first, ``<folder>/.cache/huggingface/download/<the file's folder>/<hash>.<sha256>.
incomplete``, and uses Windows' extended path for it from 256 characters on. Then it puts nine more characters into the name: one of
251 to 255 got no extended path and was too long. Each kind of file of a dataset has five such lengths of the folder, and with the
names in it 41 of 96 made-up school PCs could never load their dataset (2026-12-24, GitHub's Windows with long paths off).
"""

import ast
import os
from pathlib import Path
import tempfile

import pytest

pytest.importorskip('huggingface_hub')
pytest.importorskip('av')
pytest.importorskip('pyarrow')

import loopback_hub  # noqa: E402
from loopback_hub import LENA  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import hub_sync as HS  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from test_v3_surgery_layout import build_dataset  # noqa: E402

PKG = Path(PC.__file__).resolve().parents[1]
REAL_WINDOWS = pytest.mark.skipif(not PC.WINDOWS, reason='only Windows has a limit for a whole path')
# Of a content's folder: from the shortest one can be here to one below an account's folder of 73 characters
# (``robot_env.ROOT_MAX``) with a long name of the account and of the dataset.
LONGEST = 73 + len('\\datasets\\' + 'n' * 24 + '\\' + 'd' * 32 + '\\gen-00000000')


def test_whoever_hands_the_client_a_folder_hands_it_the_extended_path():
    found = {}
    for path in PKG.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Call) and getattr(node.func, 'attr', None) in ('snapshot_download', 'hf_hub_download'):
                found[f'{path.name}:{node.lineno}'] = [ast.unparse(k.value) for k in node.keywords if k.arg == 'local_dir']
    assert len(found) == 2 and all(len(v) == 1 and '.extended(' in v[0] for v in found.values()), found


@pytest.fixture()
def folder():
    made = Path(os.path.realpath(tempfile.mkdtemp(prefix='', dir=os.environ.get('LOCALAPPDATA'))))
    yield made
    PC.remove_tree(made)


@REAL_WINDOWS
def test_a_dataset_is_loaded_into_a_folder_of_any_length(folder, tmp_path):
    from huggingface_hub import HfApi
    (tmp_path / 'hub').mkdir()
    shortest, failed = len(str(P.new_dir(folder / 'a' / 'x'))), {}
    assert shortest <= 74, f'{folder} is too long for this test: the first length that failed was 74'
    with loopback_hub.server(tmp_path / 'hub') as hub:
        repo = 'lena-schmidt/omx_f_a'
        head = hub.store.put_tree(repo, build_dataset(tmp_path / 'made', lengths=(3, 4)))
        for length in range(shortest, LONGEST + 1):
            target = folder / 'a' / ('x' * (1 + length - shortest))
            assert len(str(P.new_dir(target))) == length
            try:
                HS.download(HfApi(endpoint=hub.endpoint, token=LENA), repo, head, target, mode='copy', disk_floor=None)
                assert (P.live_dir(target) / 'meta' / 'info.json').is_file() and not (P.live_dir(target) / '.cache').exists()
            except Exception as e:  # noqa: BLE001 — every length is tried
                failed[length] = f'{type(e).__name__}: {e}'[:200]
            PC.remove_tree(target)
    assert not failed, f'{len(failed)} of {LONGEST + 1 - shortest} lengths: {failed}'


@REAL_WINDOWS
def test_the_bytes_of_an_unfinished_file_are_seen(folder):
    """Nobody saw them under that long name, and a video that took longer than ``DOWNLOAD_STALL_S`` was ended as stalled."""
    deep = Path(PC.extended(folder / ('x' * 100) / ('y' * 100)))
    deep.mkdir(parents=True)
    (deep / ('z' * 60 + '.incomplete')).write_bytes(b'1234567')
    assert NS._tree_bytes(folder) == 7
