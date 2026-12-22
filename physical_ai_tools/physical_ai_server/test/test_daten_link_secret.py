#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The link-token secret of the native robot tier lives in memory, never in ``/run`` (E2E-14).

In the container the node and the Daten sidecar share the 32 bytes through ``/run/edubotics-daten/secret`` (a
tmpfs: the secret lives as long as the container). The native app's robot tier has no such directory (macOS has
no ``/run`` at all; on Linux it is root's), so it makes the secret at its boot and hands it over in memory: to the
node through ``link_tokens.use_process_secret`` before the node is built, and to its sidecar as the SECOND line of
the sidecar's stdin (base64url), which ``http_server.main --native`` reads and hands to the same setter. The
secret then lives as long as the tier, as it lived as long as the container. ``load_or_create_secret`` answers the
process secret and touches no file; without one it reads ``SECRET_DIR`` as it is when it is called.
"""

from __future__ import annotations

import base64
import io
import os
import secrets
import sys

import pytest

from physical_ai_server.daten import http_server as HS
from physical_ai_server.daten import link_tokens as LT
from physical_ai_server.utils import platform_compat

INTERNAL = secrets.token_urlsafe(32)


@pytest.fixture(autouse=True)
def _no_process_secret(monkeypatch):
    """Each test starts in a process with no secret set, and leaves none behind."""
    monkeypatch.setattr(LT, '_process_secret', None, raising=False)


def _no_file_system(monkeypatch):
    def refused(*args, **kwargs):
        raise AssertionError('the file system was touched')
    for name in ('makedirs', 'open', 'link', 'unlink'):
        monkeypatch.setattr(LT.os, name, refused)
    monkeypatch.setattr('builtins.open', refused)


# ── the setter ────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_process_secret_is_answered_without_touching_the_file_system(monkeypatch):
    secret = secrets.token_bytes(LT.SECRET_BYTES)
    LT.use_process_secret(secret)
    _no_file_system(monkeypatch)
    assert LT.load_or_create_secret() == secret
    assert LT.load_or_create_secret('/run/edubotics-daten') == secret


def test_tokens_minted_with_it_verify_with_it():
    secret = secrets.token_bytes(LT.SECRET_BYTES)
    LT.use_process_secret(secret)
    token = LT.mint(LT.load_or_create_secret(), LT.LIB_SCOPE)
    assert LT.read_scope(secret, token) == (LT.LIB_SCOPE, None)


def test_it_is_set_once_and_a_different_value_is_refused():
    secret = secrets.token_bytes(LT.SECRET_BYTES)
    LT.use_process_secret(secret)
    LT.use_process_secret(bytes(secret))                    # the same bytes again: nothing changes
    with pytest.raises(ValueError, match='already set'):
        LT.use_process_secret(secrets.token_bytes(LT.SECRET_BYTES))
    assert LT.load_or_create_secret() == secret


@pytest.mark.parametrize('bad', [b'', b'x' * 31, b'x' * 33, 'x' * 32, bytearray(32), None],
                         ids=['empty', '31', '33', 'str', 'bytearray', 'none'])
def test_only_32_bytes_are_a_secret(bad):
    with pytest.raises(ValueError, match='32 bytes'):
        LT.use_process_secret(bad)
    assert LT._process_secret is None


def test_without_one_the_directory_is_read_when_the_call_is_made(tmp_path, monkeypatch):
    """``SECRET_DIR`` is read at the call, not bound when the function was defined (E2E-14: a later change of the
    module's directory changed nothing). The image's case: it has no data root, as every Windows has."""
    monkeypatch.setattr(platform_compat, 'data_root', lambda: None)
    monkeypatch.setattr(LT, 'SECRET_DIR', str(tmp_path / 'daten'))
    secret = LT.load_or_create_secret()
    assert len(secret) == LT.SECRET_BYTES
    assert (tmp_path / 'daten' / 'secret').read_bytes() == secret
    # The directory's POSIX mode, where the OS keeps one. On Windows os.makedirs keeps only the read-only flag and
    # os.stat reports 0o777 for a writable directory (the platform-skip registry's emulation note), and this path
    # never runs there in the product: the native tier hands the secret over in memory (above), so only the
    # container (Linux) creates SECRET_DIR. The canary's Windows leg ran it on 2026-12-21 and read 0o777.
    if sys.platform != 'win32':
        assert oct(os.stat(tmp_path / 'daten').st_mode & 0o777) == '0o700'


def test_the_secret_is_256_bits_and_its_line_43_characters():
    assert LT.SECRET_BYTES == 32
    assert LT.SECRET_LINE_RE.pattern == '[A-Za-z0-9_-]{43}'


# ── the stdin line ────────────────────────────────────────────────────────────────────────────────────────────

def test_the_line_is_base64url_of_the_32_bytes_and_back():
    for _ in range(200):
        secret = secrets.token_bytes(LT.SECRET_BYTES)
        line = LT.secret_line(secret)
        assert LT.SECRET_LINE_RE.fullmatch(line) and '=' not in line and len(line) == 43
        assert LT.secret_from_line(line) == secret
        assert base64.urlsafe_b64decode(line + '=') == secret


@pytest.mark.parametrize('line', ['', 'x' * 42, 'x' * 44, 'x' * 42 + '=', 'ä' * 43, 'x' * 42 + ' ', 'x' * 42 + '+'],
                         ids=['empty', '42', '44', 'padding', 'umlaut', 'space', 'plus'])
def test_anything_else_is_no_secret_line(line):
    with pytest.raises(ValueError):
        LT.secret_from_line(line)


# ── the sidecar's native entry ────────────────────────────────────────────────────────────────────────────────

class _Bound:
    built = []

    def __init__(self, address, sidecar, max_connections=None):
        self.server_address = ('127.0.0.1', 45678)
        self.sidecar = sidecar
        _Bound.built.append(self)

    def serve_forever(self, poll_interval=0.5):
        pass

    def server_close(self):
        pass


class _Modules:
    class library:
        class Library:
            def __init__(self, robot_type=None):
                self.robot_type = robot_type

            def start_hint_worker(self):
                pass

            def start_remember_worker(self):
                pass

    class hub_reads:
        class HubReads:
            def __init__(self, robot_type=None):
                self.robot_type = robot_type

        @staticmethod
        def install_client_factory(timeout_s):
            pass

    def load(self):
        return self.library, self.hub_reads


def test_native_main_takes_the_link_secret_from_the_second_stdin_line(monkeypatch, capsys):
    secret = secrets.token_bytes(LT.SECRET_BYTES)
    monkeypatch.setattr(HS, 'load_modules', _Modules().load)
    monkeypatch.setattr(HS, 'Server', _Bound)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(f'{INTERNAL}\n{LT.secret_line(secret)}\nnot read\n'))
    _no_file_system(monkeypatch)
    _Bound.built.clear()
    assert HS.main(['--host', '127.0.0.1', '--port', '0', '--native']) == 0
    (server,) = _Bound.built
    assert server.sidecar.secret == secret
    assert server.sidecar.internal_secret == INTERNAL.encode('ascii')
    assert sys.stdin.readline() == 'not read\n'                    # exactly two lines were read
    assert capsys.readouterr().out == 'READY 45678\n'


@pytest.mark.parametrize('second', ['', 'x' * 42 + '\n', 'kein Geheimnis\n'], ids=['eof', '42', 'text'])
def test_a_native_start_without_a_usable_link_secret_refuses_before_any_work(monkeypatch, capsys, second):
    def refused():
        raise AssertionError('the heavy half was loaded')
    monkeypatch.setattr(HS, 'load_modules', refused)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(f'{INTERNAL}\n{second}'))
    assert HS.main(['--host', '127.0.0.1', '--port', '0', '--native']) == 2
    out = capsys.readouterr()
    assert out.out == ''
    assert out.err == ('[daten-sidecar] refusing to start: --native needs the link-token secret as the second '
                       'line of stdin (43 characters of A-Z, a-z, 0-9, - and _)\n')
    assert second.strip() == '' or second.strip() not in out.err
    assert LT._process_secret is None
