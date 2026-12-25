#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every call to the Hugging Face Hub says whose token it carries, or that it carries none (spec C, C5-06).

In the native app the library finds no token by itself (``HF_HUB_DISABLE_IMPLICIT_TOKEN``): a call that says nothing is
anonymous, and a private dataset looks missing. So the package makes its clients in one place,
``hf_token_store.hub_api()``, and asks the Hub through a client alone. Read from the source, failing closed: whatever
of ``huggingface_hub`` this fence does not know asks the Hub for something. So does an HTTP client in a module that has
no reason for one, a ``hf://`` path, and LeRobot's dataset opened without the folder it lies in. Unseen: the ``hf``
command, and a client reached through another library's module.
"""

from __future__ import annotations

import ast
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server'
ENGINE = REPO / 'native' / 'engine'
STORE = 'data_processing/hf_token_store.py'
sys.path.insert(0, str(REPO / 'native' / 'tests' / 'tools'))
import ast_fence  # noqa: E402

HUB = 'huggingface_hub'
# What makes no request of its own.
SILENT = {'huggingface_hub.CommitOperationAdd', 'huggingface_hub.CommitOperationDelete', 'huggingface_hub.ModelCard',
          'huggingface_hub.ModelCard.from_template', 'huggingface_hub.ModelCardData', 'huggingface_hub.hf_hub_url',
          'huggingface_hub.set_client_factory', 'huggingface_hub.utils.hf_raise_for_status',
          'huggingface_hub.constants.DOWNLOAD_CHUNK_SIZE', 'huggingface_hub.utils._http.default_client_factory',
          'huggingface_hub.utils._xet_progress_reporting.XetUploadProgressReporter'}
CLIENT = 'huggingface_hub.HfApi'                                 # in hub_api() alone
HEADERS = 'huggingface_hub.utils.build_hf_headers'               # with token=
SESSION = 'huggingface_hub.utils.get_session'                    # with those headers
# Through which LeRobot, ``datasets`` and the Hub's own card reach the Hub with a token of their choice.
FOREIGN = {'push_to_hub', 'load_dataset', 'pull_from_repo', 'get_safe_version'}
DATASETS = {'LeRobotDataset', 'LeRobotDatasetMetadata', 'LeRobotDatasetWrapper'}    # without root= they fetch the dataset themselves
HTTP = ('httpx', 'requests', 'urllib3', 'urllib.request', 'http.client', 'aiohttp')
# Who speaks HTTP, and with whom.
SPEAKERS = {'daten/hub_reads.py': 'the Hub, with the client factory and build_hf_headers(token=…)',
            'inference/cloud_client.py': 'the inference cloud',
            'edubotics_station/school_proxy.py': 'the school\'s proxy, about an address',
            'edubotics_station/proxy.py': 'the robot tier', 'edubotics_station/front.py': 'the page (a server)',
            'edubotics_station/system_api.py': 'the page (a server)',
            'edubotics_station/netcheck.py': 'the addresses a school frees, the Hub by a public file, as nobody',
            'edubotics_station/static.py': 'the page (a server)', 'edubotics_robot/internal_http.py': 'a server',
            'edubotics_robot/mjpeg.py': 'a server', 'edubotics_robot/rosbridge.py': 'a server'}


def _sources():
    files = [p for root in (PACKAGE, ENGINE) for p in sorted(root.rglob('*.py'))]
    assert len(files) > 100
    return files


def _token(call):
    """The value of ``token=`` in ``call``, None when it has none or says „yours“ (``True``, ``None``)."""
    for keyword in call.keywords:
        if keyword.arg == 'token' and not (isinstance(keyword.value, ast.Constant)
                                           and keyword.value.value in (True, None)):
            return keyword.value
    return None


def faults(source, name='module.py'):
    """What in ``source`` asks the Hub without saying as whom."""
    tree = ast.parse(source)
    names = ast_fence.Names(tree)
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found = [f'{node.lineno}: {why}' for node, why in ast_fence.unresolvable(tree, names, (HUB,))
             if any(isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith(HUB)
                    for n in ast.walk(node))]

    def function_of(node):
        while node is not None and not isinstance(node, ast.FunctionDef):
            node = parent.get(node)
        return node.name if node is not None else None

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            star = isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] == HUB \
                and any(alias.name == '*' for alias in node.names)
            if star:
                found.append(f'{node.lineno}: everything of {node.module}')
            spoken = [alias.name for alias in node.names] if isinstance(node, ast.Import) else \
                [node.module or ''] + [f'{node.module}.{alias.name}' for alias in node.names]
            if name not in SPEAKERS and any(s == h or s.startswith(h + '.') for s in spoken for h in HTTP):
                found.append(f'{node.lineno}: an HTTP client in a module that asks nobody')
            continue
        if isinstance(node, ast.keyword) and node.arg == 'token' and isinstance(node.value, ast.Constant) \
                and node.value.value is True:
            found.append(f'{node.value.lineno}: token=True, a token of the PC')
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Attribute, ast.Name)) \
                and getattr(node.func, 'attr', getattr(node.func, 'id', '')) in FOREIGN:
            found.append(f'{node.lineno}: {ast.unparse(node.func)}() asks by itself')
        if isinstance(node, ast.Call) and {o.rsplit('.', 1)[-1] for o in names.origins(node.func)} & DATASETS \
                and 'root' not in [k.arg for k in node.keywords]:
            found.append(f'{node.lineno}: a LeRobot dataset without its folder')
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith('hf://'):
            found.append(f'{node.lineno}: a path on the Hub')
        if isinstance(node, ast.Attribute) and node.attr == 'whoami' and function_of(node) != 'account_of':
            found.append(f'{node.lineno}: whoami outside account_of()')
        if isinstance(parent.get(node), ast.Attribute) or not isinstance(node, (ast.Name, ast.Attribute, ast.Call)):
            continue                                             # only the whole name: huggingface_hub.utils.x
        for origin in names.origins(node):
            if origin.split('.')[0] != HUB or origin in SILENT or origin.startswith('huggingface_hub.errors.'):
                continue
            call = parent.get(node)
            called = isinstance(call, ast.Call) and call.func is node
            if origin == CLIENT:
                fine = name == STORE and function_of(node) == 'hub_api' and called and _token(call) is not None
            elif origin == HEADERS:
                fine = called and _token(call) is not None
            elif origin == SESSION:
                request = parent.get(parent.get(call)) if called else None        # get_session().get(…)
                headers = [k.value for k in getattr(request, 'keywords', ()) if k.arg == 'headers']
                fine = len(headers) == 1 and isinstance(headers[0], ast.Call) \
                    and HEADERS in names.origins(headers[0].func)
            else:
                fine = isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
            if not fine:
                found.append(f'{node.lineno}: {origin} without a word on the token')
    return sorted(set(found))


def test_every_hub_entry_point_passes_a_token():
    found = {}
    for path in _sources():
        root = PACKAGE if PACKAGE in path.parents else ENGINE
        name = path.relative_to(root).as_posix()
        wrong = faults(path.read_text(encoding='utf-8'), name)
        if wrong:
            found[name] = wrong
    assert found == {}


def test_the_one_client_is_there():
    """The fence sees the factory it exempts: with its ``token=`` taken away it reports it."""
    source = (PACKAGE / STORE).read_text(encoding='utf-8')
    assert source.count('HfApi(token=token)') == 1
    assert faults(source.replace('HfApi(token=token)', 'HfApi()'), STORE)
    assert faults(source, 'data_processing/other.py')


# One fault each, in the places one would not look.
PLANTED = {
    'the module function': 'from huggingface_hub import snapshot_download\ndef f(r, t):\n    snapshot_download(r, token=t)',
    'another name': 'from huggingface_hub import hf_hub_download as fetch\nclass A:\n    get = staticmethod(fetch)',
    'the module itself': 'import huggingface_hub as hh\ndef f():\n    return [hh.whoami() for _ in range(1)]',
    'a deeper module': 'from huggingface_hub.hf_api import HfApi\nx = lambda: HfApi(token="t")',
    'a default argument': 'import huggingface_hub\ndef f(api=huggingface_hub.HfApi()):\n    pass',
    'getattr': 'import huggingface_hub as h\ngetattr(h, "upload_folder")("a")',
    'an import by its name': 'import importlib\nimportlib.import_module("huggingface_hub").create_repo("a")',
    'the PC\'s token': 'def f(api):\n    api.dataset_info("a", token=True)',
    'no token in the headers': 'from huggingface_hub.utils import build_hf_headers\nh = build_hf_headers()',
    'None in the headers': 'from huggingface_hub.utils import build_hf_headers\nh = build_hf_headers(token=None)',
    'a session of its own': 'from huggingface_hub.utils import get_session\ndef f(u):\n    return get_session().get(u)',
    'a handed-on session': 'from huggingface_hub.utils import get_session\ns = get_session()',
    'the card': 'def f(card):\n    card.push_to_hub("a")',
    'datasets': 'from datasets import load_dataset\nd = load_dataset("a/b")',
    'whoami, which looks on the PC all the same': 'def f(api):\n    return api.whoami()["name"]',
    'everything': 'from huggingface_hub import *',
    'the Hub without its library': 'import httpx\ndef f(r):\n    return httpx.get("https://huggingface.co/api/" + r)',
    'the standard library': 'from urllib import request\nrequest.urlopen("https://huggingface.co/api/a")',
    'a dataset without its folder': 'from lerobot.datasets.lerobot_dataset import LeRobotDataset as D\nD("a/b")',
    'its description alone': 'import lerobot.datasets.dataset_metadata as m\nm.LeRobotDatasetMetadata("a/b")',
    'a path on the Hub': 'def f(pd, r):\n    return pd.read_parquet(f"hf://datasets/{r}/x.parquet")',
}


@pytest.mark.parametrize('where', PLANTED)
def test_the_fence_sees_a_planted_fault(where):
    assert faults(PLANTED[where])


def test_the_fence_passes_what_says_its_token():
    assert faults('from huggingface_hub import hf_hub_url, CommitOperationAdd\n'
                  'from huggingface_hub.errors import RevisionNotFoundError\n'
                  'from huggingface_hub.utils import build_hf_headers, get_session\n'
                  'def f(api, repo, token):\n'
                  '    api.snapshot_download(repo)\n'
                  '    return get_session().get(hf_hub_url(repo, "x"), headers=build_hf_headers(token=token))\n') == []
