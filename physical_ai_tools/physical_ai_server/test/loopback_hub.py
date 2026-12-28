#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A Hugging Face Hub on 127.0.0.1 that speaks HTTP (spec C, C5-06): the product's processes reach it with the
unchanged ``huggingface_hub`` through ``HF_ENDPOINT``, so what a request really carries is seen on the wire.

The store and its rules are the fake hub's (``robotis_ai_setup/tests/test_hub_sync_upload.py``): a private repository
is 401 without a token and 404 with somebody else's. ``requests`` keeps every request's method, path and token.
``held`` stops every file's bytes, down and up, while it is set, so a transfer can be caught in the middle. ``line`` is the
line a file comes down: called with the file's path and what has been sent of it before every ``PIECE``, it may wait (a slow
line, a dead one) or raise ``ConnectionError`` (one that is cut; ``ConnectionResetError``: with a reset, which takes
what the client had not read yet). What hf_xet uploads goes up the same line, once ``xet_cas`` is the hub's own
``endpoint``: the storage takes every piece and keeps none.

``server`` in a ``with`` serves on a thread of this process. Not used in an image.
"""

from __future__ import annotations

import base64
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

HARNESS = Path(__file__).resolve().parents[3] / 'robotis_ai_setup' / 'tests' / 'test_hub_sync_upload.py'
LENA = 'hf_' + 'a' * 34
MAX = 'hf_' + 'b' * 34
TOKENS = {LENA: {'name': 'lena-schmidt', 'orgs': []}, MAX: {'name': 'max-weber', 'orgs': []}}
_REPO = r'(?P<repo>[^/]+/[^/]+)'
HOLD_LIMIT_S = 120.0
PIECE = 16384
LINGER = 'HH' if os.name == 'nt' else 'ii'         # struct linger


def _store(root):
    """The fake hub's store module over ``root``, under a name of its own."""
    spec = importlib.util.spec_from_file_location('_loopback_hub_harness', str(HARNESS))
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    code = root / 'code'
    harness.write_fakehub(code)
    spec = importlib.util.spec_from_file_location('_loopback_hub_store', str(code / 'fakehub_store.py'))
    store = importlib.util.module_from_spec(spec)
    saved = os.environ.get('FAKEHUB_ROOT')
    os.environ['FAKEHUB_ROOT'] = str(root)
    try:
        spec.loader.exec_module(store)
    finally:
        if saved is None:
            os.environ.pop('FAKEHUB_ROOT')
        else:
            os.environ['FAKEHUB_ROOT'] = saved
    for name in ('repos', 'blobs'):
        (root / name).mkdir()
    (root / 'tokens.json').write_text(json.dumps(TOKENS), encoding='utf-8')
    return store


class Hub:
    def __init__(self, root):
        self.store = _store(Path(root))
        self.requests = []                         # (method, path, token or None)
        self.held = threading.Event()              # set: file bytes wait
        self.holding = threading.Event()           # one of them waits now
        self.line = None
        self.sent_from = []                        # (a file's path, the first byte that was asked for)
        self.xet_cas = None                        # what hf_xet is told to upload to: 'local://<folder>' is its own
        self.xet_files = None                      # and where a commit then finds the files it names
        self.endpoint = None

    def bytes_pass(self):
        if self.held.is_set():
            self.holding.set()
            end = time.monotonic() + HOLD_LIMIT_S
            while self.held.is_set() and time.monotonic() < end:
                time.sleep(0.02)

    def asked(self, repo):
        """Every request about ``repo``: (method, path, token)."""
        return [r for r in self.requests if repo in r[1]]


class _Answer(Exception):
    def __init__(self, code, body=None, headers=None):
        super().__init__(code)
        self.code, self.body, self.headers = code, body, headers or {}
        self.file = None                           # the path of the file its body is


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def _do(self):
        hub, store = self.server.hub, self.server.hub.store
        length = int(self.headers.get('Content-Length') or 0)
        if self.headers.get('Transfer-Encoding', '').lower() == 'chunked':
            body = b''
            while size := int(self.rfile.readline().strip() or b'0', 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        elif hub.line and self.path.startswith('/v1/xorbs/'):
            body = b''
            while len(body) < length:
                hub.line(self.path, len(body))
                body += self.rfile.read(min(PIECE, length - len(body)))
        else:
            body = self.rfile.read(length)
        url = urlsplit(self.path)
        auth = self.headers.get('Authorization') or ''
        token = auth[len('Bearer '):] if auth.startswith('Bearer ') else (auth or None)
        hub.requests.append((self.command, unquote(url.path), token))
        try:
            answer = self._route(hub, store, unquote(url.path), url.path, parse_qs(url.query), token, body)
        except _Answer as e:
            answer = e
        except Exception as e:  # noqa: BLE001 — the store raises the client's own error classes
            code = getattr(getattr(e, 'response', None), 'status_code', None)
            name = {'RepositoryNotFoundError': 'RepoNotFound', 'RevisionNotFoundError': 'RevisionNotFound',
                    'LocalTokenNotFoundError': None}.get(type(e).__name__)
            answer = _Answer(code or (401 if 'Token' in type(e).__name__ else 500), {'error': type(e).__name__},
                             {'X-Error-Code': name} if name else {})
        self._send(answer)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = _do

    def _send(self, answer):
        data = answer.body if isinstance(answer.body, bytes) else json.dumps(answer.body).encode()
        with contextlib.suppress(OSError):
            self.send_response(answer.code)
            for key, value in answer.headers.items():
                self.send_header(key, value)
            if self.server.hub.line:               # nothing else goes over this one, whatever comes of it
                self.send_header('Connection', 'close')
            self.send_header('Content-Length', str(answer.headers.get('X-Linked-Size') or len(data)))
            self.end_headers()
            if self.command == 'HEAD':
                return
            line = answer.file and self.server.hub.line
            if not line:
                self.wfile.write(data)
                return
            for at in range(0, len(data), PIECE):
                try:
                    line(answer.file, at)
                except ConnectionResetError:
                    self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack(LINGER, 1, 0))
                    socket.close(self.connection.detach())     # now: the server would say goodbye first
                    raise
                self.wfile.write(data[at:at + PIECE])

    def _route(self, hub, FS, path, raw, query, token, body):
        def match(pattern):
            return re.fullmatch(pattern, path)

        if path == '/api/whoami-v2':
            user = FS.user(token)
            return _Answer(200, {'type': 'user', 'name': user['name'], 'orgs': [],
                                 'auth': {'accessToken': {'role': 'write'}}})
        if path == '/api/validate-yaml':
            return _Answer(200, {'errors': [], 'warnings': []})
        if path == '/api/datasets':
            return _Answer(200, self._listing(FS, (query.get('author') or [''])[0], token))
        if path == '/api/repos/create':
            return self._create(hub, FS, json.loads(body), token)
        if m := match(rf'/api/datasets/{_REPO}/tree/(?P<rev>[^/]+)(?:/(?P<below>.+))?'):
            return self._tree(FS, m, query, token)
        if m := match(rf'/api/datasets/{_REPO}/refs'):
            refs = FS.check_access(m['repo'], token)
            return _Answer(200, {'branches': [{'name': 'main', 'ref': 'refs/heads/main', 'targetCommit': refs['main']}],
                                 'converts': [], 'tags': [{'name': k, 'ref': f'refs/tags/{k}', 'targetCommit': v}
                                                          for k, v in refs['tags'].items()]})
        if m := match(rf'/api/datasets/{_REPO}/preupload/(?P<rev>[^/]+)'):
            FS.check_access(m['repo'], token, write=True)
            hub.bytes_pass()                       # every upload comes this way, also one hf_xet has a token for
            return _Answer(200, {'files': [{'path': f['path'], 'shouldIgnore': False,
                                            'uploadMode': 'lfs' if f['path'].endswith(FS.LFS_EXT) else 'regular'}
                                           for f in json.loads(body)['files']]})
        if m := match(rf'/datasets/{_REPO}\.git/info/lfs/objects/batch'):
            FS.check_access(m['repo'], token, write=True)
            return _Answer(200, {'transfer': 'basic', 'objects': [
                {'oid': o['oid'], 'size': o['size'], 'authenticated': True,
                 'actions': {'upload': {'href': f'{hub.endpoint}/blob/{o["oid"]}'}}}
                for o in json.loads(body)['objects']]})
        if m := match(r'/blob/(?P<oid>[0-9a-f]{64})'):
            hub.bytes_pass()
            return _Answer(200 if FS.put_blob(body) == m['oid'] else 400, {})
        if m := match(rf'/api/datasets/{_REPO}/xet-(?:write|read)-token/(?P<rev>[^/]+)'):
            FS.check_access(m['repo'], token, write=True)
            hub.bytes_pass()
            info = {'casUrl': hub.xet_cas, 'exp': 4102444800, 'accessToken': 'xet-' + 'c' * 20}
            return _Answer(200, info, {'X-Xet-Cas-Url': info['casUrl'], 'X-Xet-Access-Token': info['accessToken'],
                                       'X-Xet-Token-Expiration': str(info['exp'])})
        if match(r'/v1/xorbs/.+'):
            return _Answer(200, {'was_inserted': True})
        if match(r'/v1/shards'):
            return _Answer(200, {'result': 1})
        if m := match(rf'/api/datasets/{_REPO}/commit/(?P<rev>[^/]+)'):
            return self._commit(hub, FS, m['repo'], token, body)
        if m := match(rf'/api/datasets/{_REPO}/tag/(?P<rev>[^/]+)'):
            return self._tag(FS, m['repo'], m['rev'], token, body)
        if m := match(rf'/datasets/{_REPO}/resolve/(?P<rev>[^/]+)/(?P<file>.+)'):
            return self._file(hub, FS, m, token)
        if m := match(rf'/api/datasets/{_REPO}(?:/revision/(?P<rev>.+))?'):
            refs = FS.check_access(m['repo'], token)
            return _Answer(200, self._info(FS, m['repo'], refs, FS.resolve(m['repo'], refs, m['rev'])))
        return _Answer(404, {'error': 'no such route'})

    @staticmethod
    def _info(FS, repo, refs, sha):
        return {'id': repo, 'author': repo.split('/')[0], 'sha': sha, 'private': bool(refs.get('private')),
                'lastModified': refs['last_modified'], 'tags': [], 'downloads': 0, 'likes': 0,
                'siblings': [{'rfilename': p, 'size': e['size'], 'blobId': FS.blob_id(e)}
                             for p, e in sorted(FS.commit(repo, sha)['tree'].items())]}

    def _listing(self, FS, author, token):
        found = []
        for refs in sorted((FS.ROOT / 'repos' / author).glob('*/refs.json')):
            repo = f'{author}/{refs.parent.name}'
            with contextlib.suppress(Exception):
                seen = FS.check_access(repo, token)
                found.append(self._info(FS, repo, seen, seen['main']))
        return found

    @staticmethod
    def _create(hub, FS, wanted, token):
        user = FS.user(token)
        repo = f"{wanted.get('organization') or user['name']}/{wanted['name']}"
        if repo.split('/')[0] != user['name']:
            return _Answer(403, {'error': 'not yours'})
        with FS._LOCK:
            there = (FS.repo_dir(repo) / 'refs.json').exists()
            if not there:
                FS.create(repo, bool(wanted.get('private')))
        return _Answer(409 if there else 200, {'url': f'{hub.endpoint}/datasets/{repo}', 'name': repo})

    @staticmethod
    def _tree(FS, m, query, token):
        refs = FS.check_access(m['repo'], token)
        head = FS.resolve(m['repo'], refs, m['rev'])
        tree = FS.commit(m['repo'], head)['tree']
        recursive = (query.get('recursive') or ['false'])[0].lower() == 'true'
        folders = {p.rsplit('/', i)[0] for p in tree for i in range(1, p.count('/') + 1)}
        out = []
        for name in sorted(folders | set(tree)):
            if '/' in name and not recursive:
                continue
            is_folder = name in folders
            entry = {'type': 'directory', 'path': name, 'oid': FS.tree_id(tree, name), 'size': 0}
            if not is_folder:
                e = tree[name]
                entry = {'type': 'file', 'path': name, 'oid': FS.blob_id(e), 'size': e['size']}
                if e['lfs']:
                    entry['lfs'] = {'oid': e['sha256'], 'size': e['size'], 'pointerSize': 134}
            if (query.get('expand') or ['false'])[0].lower() == 'true':
                sha, c = FS.last_commit_of(m['repo'], head, name, is_folder)
                entry['lastCommit'] = {'id': sha, 'title': c['title'], 'date': c['date']}
            out.append(entry)
        return _Answer(200, out)

    @staticmethod
    def _commit(hub, FS, repo, token, body):
        FS.check_access(repo, token, write=True)
        lines = [json.loads(line) for line in body.splitlines() if line.strip()]
        header = lines[0]['value']
        with FS._LOCK:
            refs = FS.load_refs(repo)
            if header.get('parentCommit') not in (None, refs['main']):
                return _Answer(412, {'error': 'a commit has happened since'})
            tree = dict(FS.commit(repo, refs['main'])['tree'])
            for line in lines[1:]:
                value = line['value']
                if line['key'] == 'file':
                    tree[value['path']] = FS.entry_for(value['path'], base64.b64decode(value['content']))
                elif line['key'] == 'lfsFile':
                    if hub.xet_files is not None:
                        for file in Path(hub.xet_files).rglob('*'):
                            if file.is_file():
                                FS.put_blob(file.read_bytes())
                    if not FS.blob_path(value['oid']).exists():
                        return _Answer(400, {'error': 'LFS object not uploaded'})
                    tree[value['path']] = FS.entry_for(value['path'], FS.blob_path(value['oid']).read_bytes())
                else:
                    tree.pop(value['path'], None)
            sha = FS.new_commit(repo, refs, tree, header['summary'], refs['main'])
        return _Answer(200, {'commitUrl': f'{hub.endpoint}/datasets/{repo}/commit/{sha}', 'commitOid': sha,
                             'hookOutput': '', 'success': True})

    def _tag(self, FS, repo, name, token, body):
        FS.check_access(repo, token, write=True)
        with FS._LOCK:
            refs = FS.load_refs(repo)
            if self.command == 'DELETE':
                if refs['tags'].pop(name, None) is None:
                    return _Answer(404, {'error': 'no tag'}, {'X-Error-Code': 'RevisionNotFound'})
            else:
                refs['tags'][json.loads(body)['tag']] = FS.resolve(repo, refs, name)
            FS.save_refs(repo, refs)
        return _Answer(200, {})

    def _file(self, hub, FS, m, token):
        refs = FS.check_access(m['repo'], token)
        sha = FS.resolve(m['repo'], refs, m['rev'])
        entry = FS.commit(m['repo'], sha)['tree'].get(m['file'])
        if entry is None:
            return _Answer(404, {'error': 'no file'}, {'X-Error-Code': 'EntryNotFound'})
        headers = {'ETag': f'"{entry["sha256"] if entry["lfs"] else FS.blob_id(entry)}"', 'X-Repo-Commit': sha}
        if self.command == 'HEAD':
            return _Answer(200, b'', {**headers, 'X-Linked-Size': str(entry['size'])})
        hub.bytes_pass()
        data = FS.blob_path(entry['sha256']).read_bytes()
        begin = int((re.match(r'bytes=(\d+)-$', self.headers.get('Range') or '') or [0, 0])[1])
        hub.sent_from.append((m['file'], begin))
        if begin:
            headers['Content-Range'] = f'bytes {begin}-{len(data) - 1}/{len(data)}'
        answer = _Answer(206 if begin else 200, data[begin:], headers)
        answer.file = m['file']
        return answer


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128                       # a download opens eight at once; 5 refuses some under load

    def handle_error(self, request, client_address):
        pass                                       # a client that went away: a killed worker, a closed pool


@contextlib.contextmanager
def server(root):
    """A :class:`Hub` over the empty folder ``root``, served until the block ends."""
    with contextlib.suppress(ImportError):             # its client asks huggingface.co once a day for a list of its own, whatever the endpoint
        from huggingface_hub.utils import _detect_agent
        _detect_agent._registry = {}
    hub = Hub(root)
    httpd = _Server(('127.0.0.1', 0), _Handler)
    httpd.hub = hub
    hub.endpoint = f'http://127.0.0.1:{httpd.server_address[1]}'
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True, name='loopback-hub')
    thread.start()
    try:
        yield hub
    finally:
        hub.held.clear()
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def names_holding(token, *folders):
    """Every file below ``folders`` whose name or bytes hold ``token``."""
    needle, found = token.encode(), []
    for folder in folders:
        for at, _, files in os.walk(folder):
            for name in files:
                path = os.path.join(at, name)
                with contextlib.suppress(OSError), open(path, 'rb') as f:
                    if token in path or needle in f.read() or token.encode('utf-16-le') in Path(path).read_bytes():
                        found.append(path)
    return found


if __name__ == '__main__':                          # by hand: python loopback_hub.py <empty folder>
    with server(sys.argv[1]) as running:
        print(running.endpoint, flush=True)
        sys.stdin.read()
