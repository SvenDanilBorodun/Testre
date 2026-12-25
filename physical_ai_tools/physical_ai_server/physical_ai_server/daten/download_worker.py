#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The ONE dataset download process (spec §E3, S-2).

Started by the DatenService download runner as
``nice -n 10 python3 -m physical_ai_server.daten.download_worker`` with
``HF_HUB_DISABLE_XET=1`` (so the bytes land in the tmp progressively, P25) for
the page's downloads (``new``/``replace``/``copy``), the recorder's D14/D7
sync download (``sync``) and „Beide behalten"'s hub and base copies
(``keep``/``base``). It is NOT the HF worker: a Daten download never blocks
``/register_hf_user``.

Request: one JSON line on stdin ``{repo_id, revision, target_dir, mode,
display_name, robot_type, token_fp, private, meta_digest}``. Output: ``DL_PROGRESS::
{"stage", "total"|"arrived"|"done"}`` lines (the size once known; the bytes that
have come; while the files are checked, the bytes hashed so far — the supervisor's
stall rule counts both as progress, H-10) and ONE ``DL_RESULT::{"ok": true, "revision", …}`` /
``{"ok": false, "code", …}`` line. Every print tolerates a closed pipe (R-19).

The token is read once from the robot's slot (the memory slot's is the second
line on stdin); its fingerprint must be the request's (the student who started
it), and it is passed explicitly to every call. The worker watches for itself
(G-14; a changed memory slot ends it from outside, ``DownloadProcess.run``): a
changed fingerprint, or a parent that died (a node respawn — this process runs
in its own session and would outlive it with the previous student's token),
prints its result and exits (``token_changed`` / ``orphaned``); its tmp is removed by a small cleaner process
once this one has ended (``_remove_after_exit``: the download's own threads write
into the tmp until the exit, so an rmtree from inside raced them), under the
dataset's stage lock and only through a handle on the directory this worker's
stage made, taken under that stage's lock (VA-06: the next download of the same
dataset writes into the same path). The watch never cuts a swap in half: the
swap holds the exit guard, and a watch that fires then waits for it and exits
without a result of its own once the swap's result is out.

On Windows there is no cleaner: it has no ``dir_fd`` and no ``pass_fds``, and none is
needed. The supervisor, which waits for this process under the dataset's lease, runs
``hub_sync.recover`` after every end without a result ``ok``: under the stage lock it
removes the marked generation this worker built, whose number no later stage is given
while it is there, and never the dataset's own. A supervisor that dies takes this
process along (its Job Object), and the next start recovers.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

POLL_S = 0.5                           # = contract.DOWNLOAD_POLL_S (lockstep-tested)
RESULT_PREFIX = 'DL_RESULT::'
PROGRESS_PREFIX = 'DL_PROGRESS::'
_exit_guard = threading.Lock()          # held by the swap, by the result line and by a firing watch
_finished = threading.Event()
_held = {'swap': False, 'tmp': None}    # 'tmp': the handle on the tmp this worker's stage made
PIECE_BYTES = 64 * 1024                 # = what httpx reads at once; the disk gets as many writes as with 10 MB
CLEANUP_WAIT_S = 30.0                   # the cleaner's bound on waiting for this process to end
CLEANUP_LOCK_WAIT_S = 1.0               # = hub_sync.STAGE_LOCK_WAIT_S (lockstep-tested)
_TMP_SUFFIXES = ('.tmp_sync', '.tmp_keep', '.tmp_base')   # = hub_sync.tmp_path_of's suffixes

# The cleaner (_remove_after_exit), run as
# `python -I -S -c _CLEANER <pid> <tmp> <wait> <lock> <lock_wait> <handle>`: it waits
# until process <pid> has ended (gone, or a zombie: no thread of it runs any more),
# then takes the dataset's stage lock <lock> the way hub_sync.stage_lock does
# (flock, bounded wait, the file still at the path) and, while the directory its
# inherited <handle> names is still at <tmp>, empties that directory THROUGH the
# handle and removes the empty name (VA-06). The handle names the directory this
# worker's stage made, taken under the stage's lock (_claim_tmp); while it is open
# no other directory can get its inode number. The worker's lock went with its
# exit; a NEXT download of the same dataset may start right then and makes its tmp
# anew at the same deterministic path: that directory is never the handle's,
# however late the cleaner runs (a stalled cleaner that noted the directory at the
# path only once it ran removed a „Beide behalten" copy, or a killed stage's tmp
# before recovery, 2026-12-14). What it leaves, the next download of the dataset
# and boot recovery (hub_sync.recover) remove. Stdlib only; it never reads the token.
_CLEANER = r"""
import fcntl, os, shutil, sys, time
pid, tmp, wait_s = int(sys.argv[1]), sys.argv[2], float(sys.argv[3])
lock_path, lock_wait_s, handle = sys.argv[4], float(sys.argv[5]), int(sys.argv[6])

def running():
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    except FileNotFoundError:
        if os.path.exists('/proc/self/stat'):
            return False
    except OSError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True

def at_path():
    try:
        return os.path.samestat(os.fstat(handle), os.lstat(tmp))
    except OSError:
        return False

def stage_lock():
    deadline = time.monotonic() + lock_wait_s
    while True:
        try:
            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        except OSError:
            return None
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.02)
            continue
        try:
            own, at = os.fstat(fd), os.stat(lock_path)
            if (own.st_dev, own.st_ino) == (at.st_dev, at.st_ino):
                return fd
        except OSError:
            pass
        os.close(fd)

deadline = time.monotonic() + wait_s
while running() and time.monotonic() < deadline:
    time.sleep(0.005)
if at_path():
    fd = stage_lock()
    if fd is not None:
        try:
            if at_path():
                with os.scandir(handle) as entries:
                    names = [(e.name, e.is_dir(follow_symlinks=False)) for e in entries]
                for name, is_dir in names:
                    try:
                        if is_dir:
                            shutil.rmtree(name, dir_fd=handle)
                        else:
                            os.unlink(name, dir_fd=handle)
                    except OSError:
                        pass
                if at_path():
                    os.rmdir(tmp)
        except OSError:
            pass
        finally:
            os.close(fd)
"""


def _sibling(package, name):
    """A module of this package: by name in the image, by file path for the
    deps-free loaders."""
    try:
        return importlib.import_module(f'physical_ai_server.{package}.{name}')
    except ImportError:
        key = f'_edubotics_dl_{package}_{name}'
        module = sys.modules.get(key)
        if module is None:
            path = Path(__file__).resolve().parent.parent / package / f'{name}.py'
            spec = importlib.util.spec_from_file_location(key, str(path))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            spec.loader.exec_module(module)
        return module


def _say(prefix, obj):
    """One protocol line, on a line of its own. The supervisor merges stderr
    into this pipe, and snapshot_download's progress bar (``\\r`` + text, no
    newline while it runs) may stand unfinished when the watch prints its result
    from another thread (V1-1): the leading newline ends that line, so the
    marker starts its own. The whole line goes out in ONE write (atomic on a
    pipe below PIPE_BUF), so nothing lands inside it."""
    try:
        sys.stdout.write('\n' + prefix + json.dumps(obj) + '\n')
        sys.stdout.flush()
    except (BrokenPipeError, OSError, ValueError):          # R-19: a closed pipe never kills the transaction
        pass


def _slot_fp(store):
    token = store.read()
    return store.fingerprint(token) if token else None


def classify(error):
    """A library error's result code: ``not_found`` FIRST (any status, R-12),
    then ``auth`` (401/403), else ``unreachable``; ``internal`` when the hub
    library is not the cause. ``file_busy``: another program holds the dataset's
    pointer file (Windows)."""
    hub_sync = _sibling('data_processing', 'hub_sync')
    if hub_sync.PC.is_busy(error):
        return 'file_busy'
    if hub_sync.is_not_found(error):
        return 'not_found'
    kind = _sibling('data_processing', 'hf_errors').classify_hf_error(error)
    if kind == 'auth':
        return 'auth'
    if kind in ('network', 'server', 'busy'):
        return 'unreachable'
    return 'internal'


class _Arrivals:
    """How far every file has come: what is loaded again (a connection that was cut, a proxy that
    sends the whole file for its rest) is nothing new. Counted by httpx while the bytes come
    (``Response.num_bytes_downloaded``, made to follow a download): the library shows a
    file's bytes, on the disk and in its progress alike, only when a whole piece is there."""

    def __init__(self):
        self._lock = threading.Lock()
        self._open = []                      # (an answer, its file, the byte of the file it begins at)
        self._furthest = {}                  # of each file

    def begins(self, response):
        url, begin = response.request.url, 0
        if response.status_code == 206:
            rest = re.match(r'bytes (\d+)-', response.headers.get('Content-Range') or '', re.IGNORECASE)
            begin = int(rest[1]) if rest else 0
        with self._lock:
            self._open.append((response, (url.host, url.path), begin))      # the rest of the address is signed anew

    def total(self):
        with self._lock:
            going = [a for a in self._open if not a[0].is_closed]       # asked once: one may end meanwhile
            for response, file, begin in self._open:
                self._furthest[file] = max(self._furthest.get(file, 0), begin + response.num_bytes_downloaded)
            self._open = going
            return sum(self._furthest.values())


def _watch(req, tmp, parent, store, arrivals, poll_s=POLL_S):
    """G-14: the slot changed, or the supervisor died → remove the tmp, exit. And
    tell the supervisor what has come: it cannot see that from outside."""
    said = 0
    while True:
        threading.Event().wait(poll_s)
        why = None
        if _slot_fp(store) != req.get('token_fp'):
            why = 'token_changed'
        elif os.getppid() != parent:
            why = 'orphaned'
        if why:
            with _exit_guard:                                # never in the middle of a swap
                if _finished.is_set():                       # the result is out: nothing left to stop
                    return
                _say(RESULT_PREFIX, {'ok': False, 'code': why})
                _remove_after_exit(tmp)
                os._exit(3)
        with contextlib.suppress(Exception):                 # the token's watch goes on, whatever becomes of the count
            arrived = arrivals.total()
            if arrived != said:
                said = arrived
                _say(PROGRESS_PREFIX, {'stage': 'download', 'arrived': arrived})


def _lock_path_of_tmp(tmp):
    """The stage lock of the dataset a download tmp belongs to
    (``dataset_sync.lock_path`` of ``<target>`` for ``<target>.tmp_*``)."""
    tmp = Path(tmp)
    name = tmp.name
    for suffix in _TMP_SUFFIXES:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    return _sibling('data_processing', 'dataset_sync').lock_path(tmp.parent / name)


def _claim_tmp(tmp):
    """``hub_sync.download``'s ``on_tmp``: this worker's stage made its tmp, under
    the dataset's lock. Keep a handle on that directory; only the directory it names
    is ever removed for this worker (VA-06). A claim that cannot be made leaves the
    tmp to the next download of the dataset and boot recovery; on Windows none is made
    (the supervisor recovers, the module docstring), but the supervisor is told where
    the bytes arrive: the folder's name is drawn here."""
    if _sibling('data_processing', 'dataset_paths').generations_on():
        _say(PROGRESS_PREFIX, {'stage': 'download', 'tmp': str(tmp)})
        return
    try:
        _held['tmp'] = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        _held['tmp'] = None


def _remove_after_exit(tmp):
    """Have this worker's tmp removed once nothing can write into it any more. Until
    this process exits, the download's own threads keep writing into the tmp
    (snapshot_download downloads from a thread pool), and nothing stops a thread
    from outside: an rmtree from here raced them and left a partial tmp behind
    (the dead-parent test, 1 of 30 runs beside four CPU burners; with eight
    writers in a loop, 200 of 200 rmtrees, and still 182 of 200 when repeated
    until the tmp was gone). So a cleaner process of its own session waits until
    this one has ended, then removes, under the dataset's stage lock, the directory
    this worker's stage made, through the handle it inherits (``_claim_tmp``,
    VA-06). A worker whose stage made no tmp (its watch fired first) starts none:
    what is at the path then is not its own. If the cleaner cannot be started, the
    in-process rmtree of that directory is the fallback; the next download of the
    dataset and boot recovery (hub_sync.recover) remove whatever is left."""
    own = _held['tmp']
    if own is None:
        return
    try:
        lock = _lock_path_of_tmp(tmp)
        subprocess.Popen([sys.executable, '-I', '-S', '-c', _CLEANER, str(os.getpid()), str(tmp),
                          str(CLEANUP_WAIT_S), str(lock), str(CLEANUP_LOCK_WAIT_S), str(own)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True, pass_fds=(own,))
    except Exception:  # noqa: BLE001 — the fallback, never a reason not to exit
        try:
            if os.path.samestat(os.fstat(own), os.lstat(tmp)):
                shutil.rmtree(tmp, ignore_errors=True)
        except OSError:
            pass


def _use_the_hub_client(arrivals):
    """The hub library, set up for a line of any speed. ``arrivals`` hears of every answer. What
    has come is written in small pieces: a connection that ends loses the piece under way, of the
    library's 10 MB often all there was of a file. And one that was reset ends like one that was
    closed: only then the library asks for the rest. (The piece is no setting the library
    promises: a version that does not read it works as before, and
    test_download_slow_line.py is red.)"""
    import huggingface_hub
    hub_reads = _sibling('daten', 'hub_reads')

    def begins(response):
        arrivals.begins(response)
        hub_reads.let_a_reset_end_like_a_close(response)
    huggingface_hub.set_client_factory(hub_reads.make_client_factory(None, on_response=begins))
    huggingface_hub.constants.DOWNLOAD_CHUNK_SIZE = PIECE_BYTES
    sys.setrecursionlimit(100_000)           # it asks for the rest of a file by calling itself, once for every cut


def run(req, store=None, api_factory=None, watch=True):
    """One download. Returns the result dict (also printed)."""
    hub_sync = _sibling('data_processing', 'hub_sync')
    store = store or _sibling('data_processing', 'hf_token_store')
    _finished.clear()
    mode = req.get('mode')
    target = req.get('target_dir') or ''
    if mode not in hub_sync.DOWNLOAD_MODES or not target:
        return _finish({'ok': False, 'code': 'invalid'})
    if _slot_fp(store) != req.get('token_fp') or not req.get('token_fp'):
        return _finish({'ok': False, 'code': 'token_changed'})
    token = store.read()
    tmp = hub_sync.tmp_path_of(target, mode)
    arrivals = _Arrivals()
    _use_the_hub_client(arrivals)
    if watch:
        threading.Thread(target=_watch, args=(req, tmp, os.getppid(), store, arrivals), daemon=True,
                         name='daten-download-watch').start()
    api = (api_factory or store.hub_api)(token)
    try:
        r = hub_sync.download(
            api, req['repo_id'], req.get('revision') or None, Path(target), mode=mode,
            robot_type=req.get('robot_type') or None, display_name=req.get('display_name') or None,
            meta_digest=req.get('meta_digest') or None,
            progress=lambda done: _say(PROGRESS_PREFIX, {'stage': 'verify', 'done': int(done)}),
            on_total=lambda total: _say(PROGRESS_PREFIX, {'stage': 'download', 'total': int(total)}),
            before_swap=_before_swap, on_tmp=_claim_tmp)
    except hub_sync.Refused as e:
        out = {'ok': False, 'code': e.code}
        out.update({k: v for k, v in (e.extra or {}).items() if k in ('free', 'need')})
        return _finish(out)
    except Exception as e:  # noqa: BLE001 — the library's own error, classified
        print(f'download failed: {type(e).__name__}: {e}', file=sys.stderr, flush=True)
        return _finish({'ok': False, 'code': classify(e)})
    return _finish({'ok': True, 'revision': r['revision'], 'trees': r.get('trees'),
                    'private': r.get('private'), 'fetched': r.get('fetched', 0),
                    'no_base': bool(r.get('no_base')),
                    'xet_disabled': os.environ.get('HF_HUB_DISABLE_XET') == '1'})


def _before_swap():
    _exit_guard.acquire()
    _held['swap'] = True


def _finish(result):
    """Print the ONE result line under the exit guard (held already when a swap
    ran), then release it: a watch that fires afterwards prints nothing."""
    if not _held['swap']:
        _exit_guard.acquire()
    try:
        if not _finished.is_set():
            _say(RESULT_PREFIX, result)
            _finished.set()
    finally:
        _held['swap'] = False
        _exit_guard.release()
    return result


def main():
    # Before the first TLS context: a school's inspection certificate is in Windows' store alone.
    _sibling('utils', 'system_trust').trust_the_system_store()
    try:
        req = json.loads(sys.stdin.readline() or '{}')
        if not isinstance(req, dict):
            raise ValueError('request is not an object')
    except ValueError:
        _finish({'ok': False, 'code': 'invalid'})
        return 2
    store = _sibling('data_processing', 'hf_token_store')
    if store.in_memory():
        store.take(sys.stdin.readline())
    PC = _sibling('data_processing', 'dataset_paths').platform_compat
    with PC.patience(PC.ACTION_WAIT_S):
        result = run(req)
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
