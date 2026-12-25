#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One dataset transaction in a process that dies before its n-th change on the disk (spec C, C5-05). Not a
test module: ``test_dataset_generations.py`` runs it.

    python swap_steps.py <generations 0|1> <namespace folder> <what> <n> [held file ...]

``what``: ``swap`` (an edit's or a download's swap of the dataset ``ds``), ``new`` (a first download), ``split``,
``delete``, ``recover``. Every change of the disk is one step: an audit hook counts each file opened for writing,
each rename, removal and folder made, and at step ``n`` ends the process as a power cut would, with no handler
run. Prints how many steps there were; exit 9 when it died.
"""

import json
import os
from pathlib import Path
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.dirname(HERE), HERE) if p not in sys.path]
from physical_ai_server.data_processing import data_editor_v3 as E  # noqa: E402
from physical_ai_server.data_processing import dataset_sync as S  # noqa: E402
from physical_ai_server.data_processing import hub_sync as H  # noqa: E402
from physical_ai_server.utils import platform_compat as PC  # noqa: E402
from ntfs_like import NtfsLike  # noqa: E402

FILES = ('meta/info.json', 'data/chunk-000/file-000.parquet', 'videos/cam/chunk-000/file-000.mp4')
CHANGES = ('os.rename', 'os.remove', 'os.rmdir', 'os.mkdir')
WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC
steps = 0


def fill(folder, content):
    for rel in FILES:
        path = Path(folder) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{content}\n', encoding='utf-8')


def record(dataset, content):
    return {'v': 1, 'repo_id': S.folder_id(dataset), 'display_name': content,
            'files': dict.fromkeys(FILES, content)}


def build(dataset, content):
    folder = H.build_dir(dataset, '.tmp_sync')
    H.begin_build(folder)
    fill(folder, content)
    return folder


def swap(dataset, content, **k):
    H.swap_in(build(dataset, content), dataset, record(dataset, content), '.tmp_sync', '.bak_sync', **k)


def split(dataset, new, rest='rest', part='part'):
    """As ``split_episodes_v3``: both outputs built, then promoted."""
    built = build(new, part)
    E._promote_split(build(dataset, rest), built, {'path': record(dataset, rest), 'new': record(new, part)},
                     E._default_logger())


def main():
    PC.DATASET_GENERATIONS = sys.argv[1] == '1'
    PC.REPLACE_RETRY_S = PC.SCAN_WAIT_S = 0.2
    PC.patience(3600.0).__enter__()
    ns, what, die_at, held = Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5:]
    ds = ns / 'ds'

    def hook(event, args):
        global steps
        if (event in CHANGES or (event == 'open' and args[2] & WRITES)) and str(args[0]).startswith(str(ns)):
            steps += 1
            if steps == die_at:
                sys.stdout.flush()
                os._exit(9)
    sys.addaudithook(hook)
    with NtfsLike(held):
        if what in ('swap', 'new'):
            swap(ds if what == 'swap' else ns / 'fresh', 'new')
        elif what == 'split':
            split(ds, ns / 'part')
        elif what == 'delete':
            H.delete_dataset(ds)
        else:
            for name in () if PC.DATASET_GENERATIONS else ('ds', 'fresh', 'part'):
                E.recover_split(ns / name)
            for name in ('ds', 'fresh', 'part'):
                H.recover(ns / name)
    print(json.dumps({'steps': steps}))


if __name__ == '__main__':
    main()
