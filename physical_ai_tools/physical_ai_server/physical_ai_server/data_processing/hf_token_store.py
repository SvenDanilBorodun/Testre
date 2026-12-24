#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The robot's one-slot, memory-only Hugging Face token (the 042 feature).

The student's personal token reaches the robot over `/register_hf_user`. The
node never hands it back to a client: it publishes only a fingerprint and three
booleans on `/edubotics/hf_token_state`. There are two slots:

* THE FILE (the images): one file on a tmpfs, `$HF_TOKEN_PATH` (compose mounts
  `/run/edubotics-hf`). `huggingface_hub` re-reads it on every call and the
  spawned upload child inherits the env var.
* MEMORY (the native app, spec C, C5-06): a school PC has no tmpfs, and many
  students share one Windows account, so the token lies in no file, no
  environment and no command line. `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`, which the
  station sets, chooses it: the library then looks for no token on the PC, and
  every call says its own (`hub_api`). The robot tier owns the slot (`write`,
  `clear`) and hands the token to each child over what it already has, never
  the other way round: the Hugging Face worker gets it with each request, the
  download worker as its second stdin line, the Daten sidecar as its third and
  again after every change (`follow`). A child holds what it was handed (`take`).

Stdlib only, so the schema, the file mechanics and the scrubber are testable
without ROS and loadable by path. The German sentences live in
`record_texts_de.py`; this module has none.

`fingerprint()` and `TOKEN_SHAPE` are twins of
`cloud_training_api/app/services/hf_credentials.py`
(`robotis_ai_setup/tests/test_hf_token_fp_lockstep.py` holds both to one table).
"""

from __future__ import annotations

import json
import logging
import hashlib
import os
import re
import threading
from typing import Callable, List, Optional

PATH_ENV = 'HF_TOKEN_PATH'
MEMORY_ENV = 'HF_HUB_DISABLE_IMPLICIT_TOKEN'
STATE_TOPIC = '/edubotics/hf_token_state'
SCHEMA_VERSION = 1
PUBLISH_PERIOD_S = 1.0
FP_DOMAIN = b'edubotics-hf-token-fp:'
# The temp file `write()` stages the new token in (same directory, so the final
# os.replace is atomic). `clear()` removes it too: a process killed between the
# fsync and the replace must not leave a token behind that a handover forgot.
TMP_NAME = '.token.tmp'

# fullmatch only: `$` would also accept a trailing newline.
TOKEN_SHAPE = re.compile(r'hf_[A-Za-z0-9_-]{16,256}')
# Unanchored, for scrubbing free text.
TOKEN_IN_TEXT = re.compile(r'hf_[A-Za-z0-9_-]{16,}')
# An ENCRYPTED token as it arrives on /register_hf_user (hf_token_crypto's wire
# form, 2026-11-13). Not readable without the robot's key, but it is still the
# student's token in transit, so it never reaches a log either.
WIRE_IN_TEXT = re.compile(r'enc1:[0-9A-Za-z_.-]*')


_memory = None                                  # the memory slot's token
_followers: List[Callable] = []
_change = threading.Lock()                      # one change at a time, its followers told in its order


def in_memory(environ=None) -> bool:
    """The slot is this process's memory. The library's own reading of the
    variable: where it looks for no token, there is no file for it to find."""
    env = os.environ if environ is None else environ
    return (env.get(MEMORY_ENV) or '').upper() in ('1', 'ON', 'YES', 'TRUE')


def token_path(environ=None) -> Optional[str]:
    """The file slot's absolute path, or None: this image does not take a
    personal token (its compose sets no HF_TOKEN_PATH), or it is in memory."""
    env = os.environ if environ is None else environ
    raw = (env.get(PATH_ENV) or '').strip()
    return raw if raw and os.path.isabs(raw) and not in_memory(env) else None


def accepts(environ=None) -> bool:
    return in_memory(environ) or token_path(environ) is not None


def valid_shape(token) -> bool:
    return isinstance(token, str) and TOKEN_SHAPE.fullmatch(token) is not None


def fingerprint(token: str) -> str:
    """First 16 hex chars of sha256("edubotics-hf-token-fp:" + token)."""
    return hashlib.sha256(FP_DOMAIN + token.encode('utf-8')).hexdigest()[:16]


def read(path: Optional[str] = None) -> Optional[str]:
    """The stored token if the slot holds a shape-valid one, else None. Never
    raises: a missing, empty, unreadable or garbage file is 'nothing stored'."""
    if path is None and in_memory():
        return _memory
    path = path or token_path()
    if not path:
        return None
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            text = fh.read(1024)
    except (OSError, UnicodeDecodeError):
        return None
    token = text.replace('\r', '').replace('\n', '').strip()
    return token if valid_shape(token) else None


def write(token: str, path: Optional[str] = None) -> None:
    """Atomically replace the slot: temp file in the SAME directory (0600) ->
    fsync -> os.replace. A reader sees the old or the new token, never half of
    either. Raises ValueError on a bad shape, OSError on I/O trouble."""
    if path is None and in_memory():
        if not valid_shape(token):
            raise ValueError('bad token shape')
        _hold(token)
        return
    path = path or token_path()
    if not path:
        raise ValueError('no token slot')
    if not valid_shape(token):
        raise ValueError('bad token shape')
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    tmp = os.path.join(directory, TMP_NAME)
    try:
        # A leftover from a killed earlier write: never reuse its inode/mode.
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(token)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def clear(path: Optional[str] = None) -> bool:
    """Remove the slot (and a stale staging file). True when the SLOT itself was
    removed; absent is not an error, and a leftover `.token.tmp` alone is removed
    but answers False (there was no active token to take away)."""
    if path is None and in_memory():
        held = _memory is not None
        _hold(None)
        return held
    path = path or token_path()
    if not path:
        return False
    removed = False
    for candidate in (path, os.path.join(os.path.dirname(path), TMP_NAME)):
        try:
            os.unlink(candidate)
            removed = removed or candidate == path
        except FileNotFoundError:
            pass
    return removed


def _remember(token) -> None:
    global _memory
    _memory = token
    if token is not None:
        from physical_ai_server.utils import platform_compat
        platform_compat.keep_out_of_crash_reports()


def _hold(token) -> None:
    with _change:
        _remember(token)
        for push in _followers:
            push(token)


def follow(push: Callable) -> None:
    """Call ``push(token or None)`` after every change of the memory slot, on the
    thread that changed it, for as long as this process lives."""
    _followers.append(push)


def take(line) -> None:
    """A child's half of the memory slot: hold the token its parent handed over.
    Anything that is none (an empty line, the end of the pipe) is no token."""
    line = (line or '').strip()
    _remember(line if valid_shape(line) else None)


def hub_api(token=None):
    """The one place that makes a client of the Hub. ``token``: one the caller has
    read from the slot; else what the memory slot holds now, or ``False``, which
    is „none“ said aloud. With the file slot the library reads the file itself,
    at every request."""
    from huggingface_hub import HfApi
    if token is None and in_memory():
        token = read() or False
    return HfApi(token=token)


def account_of(api) -> str:
    """The account ``api`` acts as (one whoami). Without a token it raises what the
    library raises where it finds none: ``token=False`` is a ValueError there."""
    if getattr(api, 'token', None) is False:
        from huggingface_hub.errors import LocalTokenNotFoundError
        raise LocalTokenNotFoundError('there is no token')
    return api.whoami()['name']


def state_payload(seq: int, busy: bool, path: Optional[str] = None, environ=None,
                  key=None) -> dict:
    """The /edubotics/hf_token_state document, key order fixed.

    ``key`` is the node's hf_token_crypto.RobotKey (or None): when this image
    takes a token, its public half rides along as three ADDITIVE keys after the
    six of schema v1 (``enc``, ``kid``, ``pub``), so an SPA encrypts the token
    for it and an older SPA, which reads only the six, is unaffected."""
    if not accepts(environ):
        return {'v': SCHEMA_VERSION, 'seq': int(seq), 'accepts': False,
                'present': False, 'fp': None, 'busy': bool(busy)}
    token = read(path or token_path(environ))
    payload = {'v': SCHEMA_VERSION, 'seq': int(seq), 'accepts': True,
               'present': token is not None,
               'fp': fingerprint(token) if token else None, 'busy': bool(busy)}
    if key is not None:
        payload.update(key.advertisement())
    return payload


def encode_payload(payload: dict) -> str:
    return json.dumps(payload, separators=(',', ':'))


def purge_legacy(environ=None, home: Optional[str] = None) -> List[str]:
    """Delete the token files the old `huggingface-cli login` path wrote into the
    persistent `huggingface_cache` volume. Only on an image that takes a personal
    token (an image without the slot keeps its files untouched). Returns the removed
    paths; their content is never read or logged."""
    env = os.environ if environ is None else environ
    if not accepts(env):
        return []
    base = env.get('HF_HOME') or os.path.join(home or os.path.expanduser('~'), '.cache', 'huggingface')
    removed: List[str] = []
    for name in ('token', 'stored_tokens'):
        candidate = os.path.join(base, name)
        if os.path.abspath(candidate) == os.path.abspath(token_path(env) or ''):
            continue
        try:
            os.unlink(candidate)
            removed.append(candidate)
        except FileNotFoundError:
            pass
        except OSError:
            pass
    return removed


REDACTED = 'hf_***'


REDACTED_WIRE = 'enc1:***'


def _scrub(text: str) -> str:
    return WIRE_IN_TEXT.sub(REDACTED_WIRE, TOKEN_IN_TEXT.sub(REDACTED, text))


def _scrub_arg(arg):
    """One `%s` argument of a log call. A str is scrubbed; numbers, bools and
    None pass through untouched (so `%d` still formats). Any other object (an
    exception that carries the token in its message, a dict, bytes ...) is
    replaced by its scrubbed text ONLY when its text contains a token, so an
    innocent object keeps its own formatting."""
    if isinstance(arg, str):
        return _scrub(arg)
    if arg is None or isinstance(arg, (bool, int, float)):
        return arg
    try:
        text = str(arg)
    except Exception:  # noqa: BLE001 - an object whose __str__ raises is not our business
        return arg
    return _scrub(text) if (TOKEN_IN_TEXT.search(text) or WIRE_IN_TEXT.search(text)) else arg


class TokenScrubber(logging.Filter):
    """Replace any `hf_…` token in a record's message, arguments, traceback and
    stack info with `hf_***`, and any encrypted one (`enc1:…`) with `enc1:***`.

    A logger-level filter only sees records logged DIRECTLY on that logger, so a
    child logger ('huggingface_hub.lfs') slips past it; `install_log_scrubber`
    therefore also attaches the same filter to the handlers, which every
    propagated record passes. Never raises, never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = _scrub(record.msg)
            else:
                record.msg = _scrub_arg(record.msg)
            if record.args:
                if isinstance(record.args, dict):
                    record.args = {k: _scrub_arg(v) for k, v in record.args.items()}
                elif isinstance(record.args, tuple):
                    record.args = tuple(_scrub_arg(a) for a in record.args)
            # Format the traceback now (the Formatter caches it on the record),
            # so the exception's own message is scrubbed as well.
            if record.exc_info and not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = _scrub(record.exc_text)
            if record.stack_info:
                record.stack_info = _scrub(record.stack_info)
        except Exception:  # noqa: BLE001 - a log filter must never raise
            pass
        return True


SCRUBBED_LOGGERS = ('huggingface_hub', 'huggingface_hub.utils._http', 'huggingface_hub.hf_api',
                    'huggingface_hub.file_download', 'huggingface_hub._upload_large_folder',
                    'httpx', 'httpcore', 'urllib3', 'requests')


def _attach(target, scrubber: TokenScrubber) -> None:
    if not any(isinstance(f, TokenScrubber) for f in target.filters):
        target.addFilter(scrubber)


def install_log_scrubber() -> None:
    """Idempotent. Attach one TokenScrubber to the named HF/HTTP loggers AND to
    every handler that exists now (the root's and the named loggers' own), so
    child loggers and propagated records are covered too. Call it again after
    anything that creates a new handler (`HfApiWorker.__init__` runs
    `logging.basicConfig`); a handler added later has no filter until then."""
    scrubber = TokenScrubber()
    loggers = [logging.getLogger(name) for name in SCRUBBED_LOGGERS]
    for logger in loggers:
        _attach(logger, scrubber)
    for holder in [logging.getLogger()] + loggers:
        for handler in list(holder.handlers):
            _attach(handler, scrubber)
