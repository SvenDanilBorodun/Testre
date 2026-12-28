#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``workflow/code_transport.py``: the code RPC over Windows' named pipes (spec C, C6-02).

On Windows these tests run on the real pipes; elsewhere on ``fake_win_pipes.Kernel``, the model of
the driver, so the same assertions hold the code and the model. Where a socket exists, the
„behaves like a socket" tests run over an AF_UNIX pair too: one expectation, both transports.
The tests a pipe has to pass because the code RPC does are the unedited ``test_code_rpc*.py``,
``test_code_program_stop.py`` and their kin: on Windows they run through
``conftest_code_transport`` by themselves, elsewhere
``test_the_unedited_code_rpc_tests_pass_over_pipes`` runs them on the model.
"""

from __future__ import annotations

import ctypes
import errno
import importlib.util
import json
import ntpath
import os
import random
import re
import secrets
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

import child_path
from physical_ai_server.workflow import code_errors_de, code_program, code_rpc, code_transport, robot_api
from physical_ai_server.workflow.code_rpc import CodeRpcServer, FrameError, ReadAbandoned, read_frame, write_frame
from physical_ai_server.workflow.handlers.motion import WorkflowError
from physical_ai_server.workflow.workflow_manager import WorkflowContext

WINDOWS = sys.platform == 'win32'
TEST_DIR = Path(__file__).resolve().parent
REPO = TEST_DIR.parents[2]
# A package SID as DeriveAppContainerSidFromAppContainerName makes them (spike S1's, a pure function
# of its container's name).
PACKAGE_SID = ('S-1-15-2-989179720-97709072-3937194476-2192460978-738080927-753778374-1372690867')
STRANGER = 'S-1-5-21-9-9-9-1005'               # another account of the PC
# Scheduling slack of a wait on the slowest runner: a wait that ends by its bound ends within this of it.
SLACK_S = 1.0
JOIN_S = 10.0
# Both kinds are entries of native/tests/platform_skips.json for the leg they skip on.
only_the_model = pytest.mark.skipif(WINDOWS, reason='proves something of the model, or of a unix socket')
only_windows = pytest.mark.skipif(not WINDOWS, reason="needs Windows' own pipes, tokens or containers")


@pytest.fixture(autouse=True)
def kernel(monkeypatch):
    """Windows' own pipes there; elsewhere the model — and no test may misuse a handle or leave a
    thread: one that woke late would close its handle in the next test's model."""
    before = set(threading.enumerate())
    model = None
    if not WINDOWS:
        import fake_win_pipes
        model = fake_win_pipes.Kernel()
        model.install(monkeypatch.setattr)
    yield model
    for thread in set(threading.enumerate()) - before:
        thread.join(JOIN_S)
        assert not thread.is_alive(), f'{thread.name} outlived its test'
    code_transport._api.cache_clear()
    assert model is None or model.misuse == []


def _name() -> str:
    return code_transport.PIPE_PREFIX + 'edubotics-test-' + secrets.token_hex(8)


def _sddl() -> str:
    return code_transport.CONTROL_PIPE_SDDL.format(user=code_transport.current_user_sid())


def _listener(max_instances=8):
    listener = code_transport.PipeListener(_name(), _sddl(), max_instances)
    listener.settimeout(JOIN_S)
    return listener


def _accepted(listener):
    """(the server's end, the client's end) of one connection."""
    client = code_transport.connect(listener.address, JOIN_S)
    server, _ = listener.accept()
    return server, client


def _next_accepted(listener):
    """:func:`_accepted` for a listener whose instances were all in use: it makes the next one in accept."""
    out = []
    thread, _ = _in_thread(lambda: out.append(listener.accept()[0]))
    give_up = time.monotonic() + JOIN_S
    while True:
        try:
            client = code_transport.connect(listener.address, JOIN_S)
            break
        except FileNotFoundError:
            assert time.monotonic() < give_up
            time.sleep(0.01)
    thread.join(JOIN_S)
    return out[0], client


class _Pair:
    """Two connected ends over one transport."""

    def __init__(self, kind):
        self.listener = None
        if kind == 'socket':
            self.a, self.b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        else:
            self.listener = _listener()
            self.a, self.b = _accepted(self.listener)

    def close(self):
        for thing in (self.a, self.b, self.listener):
            if thing is not None:
                thing.close()


@pytest.fixture(params=['pipe'] if WINDOWS else ['socket', 'pipe'])
def pair(request, kernel):
    ends = _Pair(request.param)
    yield ends
    ends.close()


@pytest.fixture
def pipe(kernel):
    ends = _Pair('pipe')
    yield ends
    ends.close()


def _recv(end, size):
    buffer = bytearray(size)
    return bytes(buffer[:end.recv_into(memoryview(buffer), size)])


def _in_thread(function):
    """``function`` in a thread; the list gets its result or its exception."""
    out = []

    def run():
        try:
            out.append(function())
        except Exception as exc:  # noqa: BLE001 - judged by the test
            out.append(exc)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, out


# ══════════════════════════════════════════════════════════════════════════
# like a socket: timeouts, partial reads, the end of the stream
# ══════════════════════════════════════════════════════════════════════════

def test_settimeout_and_partial_reads_behave_like_a_socket(pair):
    a, b = pair.a, pair.b
    # Nothing there: the wait ends by its bound, as socket.timeout, and takes nothing with it.
    a.settimeout(0.2)
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        _recv(a, 4)
    assert 0.15 <= time.monotonic() - t0 <= 0.2 + SLACK_S
    # A read answers what is there, never waits for the rest, and leaves what it did not ask for.
    b.sendall(b'abc')
    assert _recv(a, 8) == b'abc'
    b.sendall(b'defgh')
    assert _recv(a, 2) == b'de'
    assert _recv(a, 8) == b'fgh'
    with pytest.raises(socket.timeout):
        _recv(a, 1)
    # Data that comes while the read waits ends the wait; no timeout waits as long as it takes.
    a.settimeout(None)
    thread, _ = _in_thread(lambda: (time.sleep(0.3), b.sendall(b'spaet')))
    assert _recv(a, 8) == b'spaet'
    thread.join(JOIN_S)
    # What was written before the peer's close is read first; then the end, again and again.
    b.sendall(b'letzte')
    b.close()
    assert _recv(a, 3) == b'let'
    assert _recv(a, 8) == b'zte'
    assert _recv(a, 8) == b'' and _recv(a, 8) == b''
    with pytest.raises(OSError):
        for _ in range(3):                      # a socket may take one more write
            a.sendall(b'x')


def test_a_half_written_frame_then_silence_is_abandoned_within_the_same_timeout(pair):
    """Acceptance (4): the frame stays whole across the timeouts, and the end comes as on a socket."""
    body = json.dumps({'m': 'home', 'a': []}).encode()
    pair.b.sendall(struct.pack('>I', len(body)) + body[:7])
    polls = []

    def go_on():
        polls.append(time.monotonic())
        return len(polls) < 3
    t0 = time.monotonic()
    with pytest.raises(ReadAbandoned):
        read_frame(pair.a, 4096, timeout_s=0.1, should_continue=go_on)
    assert len(polls) == 3 and 0.2 <= time.monotonic() - t0 <= 0.3 + SLACK_S
    # The whole-frame bound of the hello, against a peer that drips.
    pair.b.sendall(b'\x00')
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        read_frame(pair.a, 4096, timeout_s=0.1, deadline_s=0.4, should_continue=lambda: True)
    assert 0.35 <= time.monotonic() - t0 <= 0.4 + SLACK_S


def test_a_frame_in_pieces_is_read_whole_across_timeouts(pair):
    frame = json.dumps({'m': 'log', 'a': ['ü' * 3000]}, ensure_ascii=False).encode()
    data = struct.pack('>I', len(frame)) + frame

    def drip():
        for start in range(0, len(data), 1500):
            pair.b.sendall(data[start:start + 1500])
            time.sleep(0.03)
    thread, _ = _in_thread(drip)
    got = read_frame(pair.a, 65536, timeout_s=0.01, should_continue=lambda: True, deadline_s=JOIN_S)
    thread.join(JOIN_S)
    assert got == {'m': 'log', 'a': ['ü' * 3000]}


def test_a_peer_that_vanishes_mid_frame_ends_the_frame_not_the_reader(pair):
    pair.b.sendall(struct.pack('>I', 100) + b'{"m"')
    pair.b.close()
    with pytest.raises(FrameError):
        read_frame(pair.a, 4096, timeout_s=1.0)


def test_a_reply_written_before_the_close_still_reaches_the_peer(pair):
    """„Die Nachricht an den Roboter ist zu groß." is written and the connection closed at once."""
    write_frame(pair.a, {'ok': False, 'e': 'zu groß'}, 4096)
    pair.a.shutdown(socket.SHUT_RDWR)
    pair.a.close()
    assert read_frame(pair.b, 4096, timeout_s=1.0) == {'ok': False, 'e': 'zu groß'}
    assert read_frame(pair.b, 4096, timeout_s=1.0) is None


# ══════════════════════════════════════════════════════════════════════════
# cancelled reads and writes
# ══════════════════════════════════════════════════════════════════════════

def test_data_that_arrives_as_the_wait_ends_is_never_lost(pipe):
    """The race of a cancelled read: the bytes a read took in the moment its time was up belong to
    the caller. Numbered bytes, sent with pauses around what the shortest wait really takes here
    (about 1 ms, or one tick of a Windows timer, 15.6 ms)."""
    pipe.a.settimeout(0.001)
    t0 = time.monotonic()
    for _ in range(10):
        with pytest.raises(socket.timeout):
            _recv(pipe.a, 4)
    wait = (time.monotonic() - t0) / 10
    pieces = [struct.pack('>IIIII', *range(n, n + 5)) for n in range(0, 2000, 5)]
    pauses = random.Random(7)

    def write():
        for piece in pieces:
            time.sleep(wait * pauses.uniform(0.5, 1.5))
            pipe.b.sendall(piece)
    thread, out = _in_thread(write)
    got, timeouts, give_up = bytearray(), 0, time.monotonic() + 60
    while len(got) < 20 * len(pieces) and time.monotonic() < give_up:
        try:
            got += _recv(pipe.a, 4096)
        except socket.timeout:
            timeouts += 1
    thread.join(JOIN_S)
    assert out == [None] and bytes(got) == b''.join(pieces)
    assert timeouts > 20, f'only {timeouts} reads were cancelled: this proved nothing'


@only_the_model
def test_a_read_and_a_write_that_end_in_the_moment_of_their_cancel_count(pipe, kernel):
    pipe.a.settimeout(0.05)
    kernel.on_cancel = lambda: pipe.b.sendall(b'gerade noch')
    assert _recv(pipe.a, 64) == b'gerade noch'
    big = bytes(code_transport.PIPE_BUFFER_BYTES + 10)
    kernel.on_cancel = lambda: _recv(pipe.b, len(big))
    pipe.a.sendall(big)                        # no timeout: the reader took it all


def test_a_client_that_never_reads_cannot_hold_the_writer(pair):
    pair.a.settimeout(0.3)
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        pair.a.sendall(bytes(1_000_000))
    assert 0.25 <= time.monotonic() - t0 <= 0.3 + SLACK_S


def test_a_frame_larger_than_the_pipes_buffer_is_sent_whole(pair):
    frame = {'files': {'main.py': 'x' * (3 * code_transport.PIPE_BUFFER_BYTES)}}
    thread, out = _in_thread(lambda: write_frame(pair.a, frame, 1 << 20, timeout_s=JOIN_S))
    assert read_frame(pair.b, 1 << 20, timeout_s=JOIN_S) == frame
    thread.join(JOIN_S)
    assert out == [None]


# ══════════════════════════════════════════════════════════════════════════
# a close from another thread
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize('how', ['shutdown', 'close'])
def test_ending_a_connection_wakes_its_reader_and_its_writer(pipe, how):
    """The run's close ends every connection from the manager's thread while a reader waits on it."""
    pipe.a.settimeout(None)
    reader, read = _in_thread(lambda: _recv(pipe.a, 16))
    writer, wrote = _in_thread(lambda: pipe.a.sendall(bytes(1_000_000)))
    time.sleep(0.2)
    assert reader.is_alive() and writer.is_alive()
    t0 = time.monotonic()
    pipe.a.shutdown(socket.SHUT_RDWR) if how == 'shutdown' else pipe.a.close()
    assert time.monotonic() - t0 <= SLACK_S, 'the close itself never waits for them'
    reader.join(JOIN_S)
    writer.join(JOIN_S)
    assert time.monotonic() - t0 <= SLACK_S
    assert read == [b''] and isinstance(wrote[0], OSError) and not isinstance(wrote[0], socket.timeout)
    # Ended for good: no later call reaches a handle that may be somebody else's by now.
    pipe.a.close()
    assert _recv(pipe.a, 4) == b''
    with pytest.raises(OSError):
        pipe.a.sendall(b'x')


def test_a_close_racing_every_read_never_touches_a_closed_handle(kernel):
    listener = _listener()
    for turn in range(300):
        server, client = _accepted(listener)
        server.settimeout(0.001 if turn % 2 else None)

        def read_on():
            while True:
                try:
                    if not _recv(server, 64):
                        return
                except socket.timeout:
                    pass
        reader, out = _in_thread(read_on)
        if turn % 3:
            time.sleep(0.0005 * (turn % 5))
        client.sendall(b'x')
        server.close()
        reader.join(JOIN_S)
        client.close()
        assert out == [None], (turn, out)
    listener.close()
    if kernel is not None:
        assert kernel.pipe_handles() == 0


def test_a_handle_is_given_back_once_even_if_that_fails(pipe, monkeypatch):
    """After the first CloseHandle the number may be another object's: it is never tried again."""
    real, asked = code_transport._winapi.CloseHandle, []

    def failing(handle):
        asked.append(handle)
        raise OSError(9, 'The handle is invalid')
    monkeypatch.setattr(code_transport._winapi, 'CloseHandle', failing)
    with pytest.raises(OSError):
        pipe.a.close()
    pipe.a.close()
    monkeypatch.setattr(code_transport._winapi, 'CloseHandle', real)
    assert len(asked) == 1
    real(asked[0])


# ══════════════════════════════════════════════════════════════════════════
# the listener
# ══════════════════════════════════════════════════════════════════════════

def test_accept_polls_and_a_close_wakes_it():
    listener = _listener()
    listener.settimeout(0.1)
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        listener.accept()
    assert 0.05 <= time.monotonic() - t0 <= 0.1 + SLACK_S
    server, client = _accepted(listener)       # the instance that waited is still the listening one
    client.sendall(b'da')
    assert _recv(server, 8) == b'da'
    listener.settimeout(None)
    thread, out = _in_thread(listener.accept)
    time.sleep(0.2)
    t0 = time.monotonic()
    listener.close()
    thread.join(JOIN_S)
    assert time.monotonic() - t0 <= SLACK_S
    assert isinstance(out[0], OSError) and not isinstance(out[0], socket.timeout)
    with pytest.raises(OSError):
        listener.accept()
    client.sendall(b'noch')                    # an accepted connection outlives its listener
    assert _recv(server, 8) == b'noch'
    server.close()
    client.close()
    with pytest.raises(FileNotFoundError):
        code_transport.connect(listener.address, 5.0)


def test_a_name_somebody_holds_is_refused():
    listener = _listener()
    with pytest.raises(OSError):
        code_transport.PipeListener(listener.address, _sddl(), 4)
    listener.close()
    code_transport.PipeListener(listener.address, _sddl(), 4).close()


def test_a_client_that_came_and_left_is_a_connection_that_ended():
    listener = _listener()
    code_transport.connect(listener.address, 1.0).close()
    server, _ = listener.accept()
    assert _recv(server, 4) == b''
    server.close()
    # The next one waits like every other.
    server, client = _accepted(listener)
    for end in (server, client, listener):
        end.close()


@pytest.mark.parametrize('stays', [True, False])
def test_a_client_faster_than_the_listeners_wait_is_not_lost(stays, monkeypatch):
    """A pipe can be opened the moment it exists, before the listener waits on it (ERROR_PIPE_CONNECTED),
    and such a client may be gone again by then (ERROR_NO_DATA)."""
    winapi, early = code_transport._winapi, []
    wait_for_a_client = winapi.ConnectNamedPipe

    def too_late(handle, overlapped=False):
        if not early:
            early.append(code_transport.connect(name, 1.0))
            if not stays:
                early[0].close()
        return wait_for_a_client(handle, overlapped=overlapped)
    monkeypatch.setattr(winapi, 'ConnectNamedPipe', too_late)
    name = _name()
    listener = code_transport.PipeListener(name, _sddl(), 4)
    listener.settimeout(JOIN_S)
    server, _ = listener.accept()
    if stays:
        early[0].sendall(b'schnell')
    assert _recv(server, 16) == (b'schnell' if stays else b'')
    for end in (server, early[0], listener):
        end.close()


def test_a_listener_that_cannot_wait_leaves_no_handle(kernel, monkeypatch):
    def refused(handle, overlapped=False):
        error = OSError(22, 'Insufficient system resources')
        error.winerror = 1450
        raise error
    sddl, name = _sddl(), _name()
    monkeypatch.setattr(code_transport._winapi, 'ConnectNamedPipe', refused)
    with pytest.raises(OSError):
        code_transport.PipeListener(name, sddl, 4)
    with pytest.raises(FileNotFoundError):     # the name is free: no instance of it is left
        code_transport.connect(name, 1.0)
    if kernel is not None:
        assert kernel.pipe_handles() == 0


def test_no_free_instance_makes_a_client_wait_at_most_its_timeout(kernel):
    """nMaxInstances counts a connection until both its ends are closed. A client that finds every
    instance taken waits, bounded; the listener takes the next one as soon as one is free."""
    listener = _listener(max_instances=2)
    first = _accepted(listener)
    second = _accepted(listener)
    listener.settimeout(0.1)
    with pytest.raises(OSError):
        listener.accept()                      # two of two in use
    t0 = time.monotonic()
    with pytest.raises(OSError) as raised:
        code_transport.connect(listener.address, 0.3)
    assert 0.25 <= time.monotonic() - t0 <= 0.3 + SLACK_S and not isinstance(raised.value, FileNotFoundError)
    if kernel is not None:
        assert len(kernel.opened) <= 5, 'it waits for an instance, it does not try in a circle'
    first[0].close()
    with pytest.raises(OSError):
        listener.accept()                      # its client still holds the instance
    thread, out = _in_thread(lambda: code_transport.connect(listener.address, JOIN_S))
    first[1].close()
    give_up = time.monotonic() + JOIN_S
    while time.monotonic() < give_up:
        try:
            server, _ = listener.accept()
            break
        except OSError:
            time.sleep(0.01)
    thread.join(JOIN_S)
    out[0].sendall(b'jetzt')
    server.settimeout(JOIN_S)
    assert _recv(server, 8) == b'jetzt'
    for end in (server, out[0], *second, listener):
        end.close()


def test_thousands_of_connections_leave_no_handle_and_no_thread(kernel):
    threads = threading.active_count()
    listener = _listener()
    before = _handles(kernel)
    for turn in range(2000):
        server, client = _accepted(listener)
        client.sendall(b'hallo')
        if turn % 4 == 0:                      # a read that timed out
            _recv(server, 5)
            server.settimeout(0.0001)
            with pytest.raises(socket.timeout):
                _recv(server, 5)
        first, last = (server, client) if turn % 2 else (client, server)
        first.close()
        last.close()
    assert abs(_handles(kernel) - before) <= (0 if kernel else 20)
    listener.close()
    assert threading.active_count() <= threads
    if kernel is not None:
        assert kernel.handles == {} and kernel.pipes == {} and not _allocations(kernel)


def _handles(kernel) -> int:
    if kernel is not None:
        return len(kernel.handles)
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    count = ctypes.c_uint32()
    assert kernel32.GetProcessHandleCount(ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(count))
    return count.value


def _allocations(kernel):
    """What LocalFree still owes (a token's SID lives in the caller's own buffer)."""
    return [text for block, text in kernel.descriptors.values() if block is not None and text != _user(kernel)]


def _user(_kernel):
    import fake_win_pipes
    return fake_win_pipes.USER_SID


# ══════════════════════════════════════════════════════════════════════════
# who may open what
# ══════════════════════════════════════════════════════════════════════════

def test_the_numbers():
    assert code_transport.PIPE_BUFFER_BYTES == 65536      # one largest data frame
    assert robot_api.RPC_LIMITS.MAX_FRAME_BYTES == 65536
    assert code_transport._PIPE_REJECT_REMOTE_CLIENTS == 0x8
    # A stub that finds every instance taken outlasts the listener's poll eight times over.
    assert robot_api._PIPE_WAIT_S == 2.0
    assert code_rpc._ACCEPT_POLL_S == 0.25


def test_the_two_security_descriptors():
    """Acceptance (5). No low-integrity label: spike S1 opened the namespace pipe from inside the
    container without one (`S1.run_pipe_without_low_label`), and with one every low-integrity process
    of the user would pass. 0x12019b is GRGW without FILE_CREATE_PIPE_INSTANCE (Microsoft's advice);
    the container opens the pipe with it (GitHub run 51017581770). The control pipe never names the
    package; both name their owner."""
    assert code_transport.DATA_PIPE_SDDL == 'O:{user}D:P(A;;GA;;;{user})(A;;0x12019b;;;{package})'
    assert code_transport.CONTROL_PIPE_SDDL == 'O:{user}D:P(A;;GA;;;{user})'


@only_the_model
def test_the_pipes_are_created_with_their_descriptor_and_their_flags(kernel):
    user = _user(kernel)
    data, client_address = code_transport.listen_for_run(PACKAGE_SID, 5)
    _listener().close()
    first, control = kernel.created
    # Outside the container's folder, which goes with the container's last program and can be shut by one.
    assert first[0] == data.address == client_address
    assert re.fullmatch(r'\\\\\.\\pipe\\edubotics-rpc-[0-9a-f]{32}', client_address)
    assert first[6] == f'O:{user}D:P(A;;GA;;;{user})(A;;0x12019b;;;{PACKAGE_SID})'
    assert control[6] == f'O:{user}D:P(A;;GA;;;{user})'
    for _, open_mode, pipe_mode, max_instances, out_size, in_size, _ in (first, control):
        assert open_mode == 0x3 | 0x40000000 | 0x00080000      # duplex, overlapped, first instance
        assert pipe_mode == 0x8                                # bytes, waiting, remote clients rejected
        assert out_size == in_size == 65536
    assert (first[3], control[3]) == (5, 8)
    assert _allocations(kernel) == [], 'a SID, a descriptor or a text never freed'
    server, client = _accepted(data)
    # Every later instance differs in one thing only: the first alone claims the name.
    assert kernel.created[2:] == [(first[0], 0x3 | 0x40000000, *first[2:])]
    for end in (server, client, data):
        end.close()


@pytest.mark.parametrize('sid', ['', 'kein SID', 'S-1-1-0)(A;;GA;;;WD', 'S-1-1-0', 'S-1-15-2-1', PACKAGE_SID + ')(A;;GA;;;WD',
                                 PACKAGE_SID.replace('S-1-15-2', 'S-1-15-3')])
def test_what_names_no_container_never_reaches_a_descriptor(sid, kernel):
    """Everybody, every container of the PC, a capability: the pipe's name can be listed, so its list is what keeps them out."""
    with pytest.raises(OSError):
        code_transport.listen_for_run(sid, 5)
    if kernel is not None:
        assert kernel.created == []


@only_the_model
def test_a_name_a_stranger_took_meanwhile_is_never_joined(kernel):
    """Every instance in use and then all gone at once: the name is free until the listener makes its next
    instance, and an instance made on a stranger's pipe would live under the stranger's descriptor."""
    listener = _listener(max_instances=2)
    for end in (*_accepted(listener), *_accepted(listener)):
        end.close()
    assert listener.address.lower() not in kernel.pipes
    stranger = code_transport.PipeListener(
        listener.address, f'O:{STRANGER}D:P(A;;GA;;;{STRANGER})(A;;GA;;;{code_transport.current_user_sid()})', 2)
    with pytest.raises(PermissionError):
        listener.accept()
    assert kernel.pipe_handles() == 1, 'the instance on the stranger\'s pipe is closed again'
    stranger.close()
    server, client = _next_accepted(listener)  # and the listener goes on once the name is free
    for end in (server, client, listener):
        end.close()


def test_a_wait_that_ended_with_its_thread_is_no_client(kernel):
    """Windows cancels what a thread started when that thread ends, the listener's first wait too. No
    client has come: the accepting thread waits on."""
    made = []
    thread, _ = _in_thread(lambda: made.append(_listener()))
    thread.join(JOIN_S)
    listener = made[0]
    if kernel is not None:                     # what Windows does by itself
        with kernel.changed:
            _, operation = listener._waiting
            kernel.withdraw(operation)
            operation._pending = False
            operation._finish(0, 995)
    listener.settimeout(0.1)
    with pytest.raises(socket.timeout):
        listener.accept()
    listener.settimeout(JOIN_S)
    server, client = _accepted(listener)
    client.sendall(b'da')
    assert _recv(server, 4) == b'da'
    for end in (server, client, listener):
        end.close()


@only_the_model
def test_a_control_pipe_of_another_account_is_never_spoken_to(kernel):
    """Whoever holds the control pipe is handed the student's program: the client reads who owns the
    pipe before it says a word."""
    name = _name()
    listener = code_transport.PipeListener(
        name, f'O:{STRANGER}D:P(A;;GA;;;{STRANGER})(A;;GA;;;{code_transport.current_user_sid()})', 2)
    with pytest.raises(PermissionError):
        code_transport.connect(name, 1.0)
    listener.close()
    assert kernel.pipe_handles() == 0


def test_a_connection_keeps_the_timeout_it_was_made_with(kernel):
    """As a socket's settimeout before its connect. And its server cannot act as this account
    (SECURITY_ANONYMOUS): whoever holds the pipe learns nothing from who opened it."""
    listener = _listener()
    client = code_transport.connect(listener.address, 0.2)
    with pytest.raises(socket.timeout):
        _recv(client, 1)
    client.close()
    listener.close()
    if kernel is not None:                     # FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT
        assert kernel.opened == [(listener.address, 0x40000000 | 0x00100000)]


def test_a_missing_pipe_is_refused_at_once():
    t0 = time.monotonic()
    with pytest.raises(FileNotFoundError):
        code_transport.connect(_name(), 5.0)
    assert time.monotonic() - t0 <= SLACK_S


def test_the_module_needs_the_standard_library_alone():
    """The sandbox broker (C6-03) loads this file by itself."""
    code = ('import importlib.util, sys; before = set(sys.modules)\n'
            f'spec = importlib.util.spec_from_file_location("t", {str(code_transport.__file__)!r})\n'
            'module = importlib.util.module_from_spec(spec)\n'
            'sys.modules["t"] = module; spec.loader.exec_module(module)\n'
            'loaded = {name.split(".")[0] for name in set(sys.modules) - before}\n'
            'print(sorted(loaded - set(sys.stdlib_module_names) - {"t"}))')
    done = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, timeout=120)
    assert (done.returncode, done.stdout.strip()) == (0, '[]'), done.stderr


# ══════════════════════════════════════════════════════════════════════════
# one data pipe per run (CodeRpcServer on Windows)
# ══════════════════════════════════════════════════════════════════════════

def _ctx(**over):
    ctx = WorkflowContext(publisher=lambda pts: None, log=lambda line: None, var_lock=threading.RLock(),
                          claim_lock=threading.RLock(), **over)
    ctx.code_language = 'python'
    return ctx


@pytest.fixture
def server(monkeypatch):
    """The server as the node builds it on Windows, from the two names the station hands down."""
    monkeypatch.setenv('CODE_PACKAGE_SID', PACKAGE_SID)
    monkeypatch.setenv('CODE_CONTROL_PIPE', _name())
    srv = CodeRpcServer.over_pipes()
    yield srv
    srv.close()


def _call(end, method, args, number=1):
    write_frame(end, {'id': number, 'm': method, 'a': args}, 65536)
    return read_frame(end, 65536, timeout_s=JOIN_S)


def _student(session):
    """A client of the run's pipe, by the name the container is given."""
    end = code_transport.connect(session.rpc_address, JOIN_S)
    assert _call(end, '__hello', [session.token])['ok'] is True
    return end


def test_every_run_has_a_pipe_of_its_own(server):
    one, two = server.open_run(_ctx()), server.open_run(_ctx())
    assert one.rpc_address != two.rpc_address
    for session in (one, two):
        assert session.token not in session.rpc_address, 'every process of the PC can list pipe names'
        end = _student(session)
        assert _call(end, 'counter_reset', ['Punkte'], 2) == {'id': 2, 'ok': True, 'r': None}
        server.close_run(session)
        # The run's end closes the connection AND retires the name.
        assert read_frame(end, 65536, timeout_s=2.0) is None
        end.close()
        with pytest.raises(FileNotFoundError):
            code_transport.connect(session.listener.address, 5.0)


def test_another_runs_pipe_opens_and_only_the_token_decides(server):
    """Every run of an account has the same descriptor, and pipe names can be listed: a process a run left
    behind can open the next run's pipe. Its own token is retired by then, and nothing else is served."""
    old, new = server.open_run(_ctx()), server.open_run(_ctx())
    server.close_run(old)
    end = code_transport.connect(new.listener.address, JOIN_S)
    write_frame(end, {'id': 1, 'm': '__hello', 'a': [old.token]}, 65536)
    assert read_frame(end, 65536, timeout_s=JOIN_S) is None and new.frames_decoded == 0
    end.close()
    server.close_run(new)


def test_a_run_takes_four_connections_and_a_fifth_is_closed(server):
    session = server.open_run(_ctx())
    ends = [_student(session) for _ in range(code_rpc.CODE_RPC_MAX_CONNECTIONS_PER_RUN)]
    fifth = code_transport.connect(session.listener.address, JOIN_S)
    write_frame(fifth, {'id': 1, 'm': '__hello', 'a': [session.token]}, 65536)
    assert read_frame(fifth, 65536, timeout_s=JOIN_S) is None
    fifth.close()
    ends.pop().close()
    give_up = time.monotonic() + JOIN_S
    while len(session._conns) == 4 and time.monotonic() < give_up:
        time.sleep(0.01)                       # its reader has met the end
    ends.append(_student(session))             # the freed place serves the stub's reconnect
    assert _call(ends[-1], 'log', ['wieder da'], 2)['ok'] is True
    server.close_run(session)
    for end in ends:
        end.close()


def test_a_held_name_fails_the_start_in_german_and_leaves_nothing(server, monkeypatch):
    monkeypatch.setattr(code_transport.secrets, 'token_hex', lambda n: 'ab' * n)
    squatter, _ = code_transport.listen_for_run(PACKAGE_SID, 5)
    threads = threading.active_count()
    with pytest.raises(WorkflowError) as raised:
        server.open_run(_ctx())
    assert str(raised.value) == code_errors_de.sentence('runner_down')
    assert threading.active_count() <= threads and server._sessions == {}
    squatter.close()


def test_hundreds_of_runs_leave_no_handle_and_no_thread(server, kernel):
    """The threads that serve a run end by themselves, a moment after ``close_run`` and with a handle or two in
    hand until then. A baseline with one of them in it makes the last run's look like a leak, and hides a real one."""
    others = set(threading.enumerate())

    def left(at_most):
        """What the runs still hold, once that is no thread and no handle too many, or after JOIN_S."""
        give_up = time.monotonic() + JOIN_S
        while True:
            threads = [thread.name for thread in set(threading.enumerate()) - others]
            handles = _handles(kernel)         # after the threads: what they held is given back by then
            if (not threads and handles <= at_most) or time.monotonic() >= give_up:
                return threads, handles
            time.sleep(0.01)
    server.close_run(server.open_run(_ctx()))
    threads, before = left(sys.maxsize)
    assert threads == [] and (kernel is None or before == 0)
    for _ in range(300):
        session = server.open_run(_ctx())
        end = _student(session)
        server.close_run(session)
        end.close()
    at_most = before + (0 if kernel else 20)
    threads, handles = left(at_most)
    assert threads == [] and handles <= at_most


@pytest.mark.parametrize('sid, control', [(None, 'gut'), ('', 'gut'), (PACKAGE_SID, None), (PACKAGE_SID, ''),
                                          (PACKAGE_SID, 'C:\\Temp\\runner.sock')])
def test_without_both_names_from_the_station_there_is_no_code_server(sid, control, monkeypatch):
    for name, value in (('CODE_PACKAGE_SID', sid), ('CODE_CONTROL_PIPE', _name() if control == 'gut' else control)):
        monkeypatch.delenv(name, raising=False)
        if value is not None:
            monkeypatch.setenv(name, value)
    with pytest.raises(OSError):
        CodeRpcServer.over_pipes()


def test_the_control_pipe_is_the_one_the_station_named(server):
    """A name nobody can guess, so no other account holds it before the broker does."""
    assert server.control_path == os.environ['CODE_CONTROL_PIPE']
    assert code_program.CodeProgram('python', {'main.py': ''}, 'lauf-1', server)._control_path == server.control_path


class _Broker:
    """C6-03's broker reduced to its control pipe: takes `start`, never answers `kill`."""

    def __init__(self, address):
        self.frames, self.kill_at, self.conns = [], None, []
        self.listener = code_transport.PipeListener(address, _sddl(), 8)
        self.listener.settimeout(0.1)
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while not self.closed.is_set():
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.conns.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        try:
            while (frame := read_frame(conn, 1 << 20, timeout_s=0.1,
                                       should_continue=lambda: not self.closed.is_set())) is not None:
                self.frames.append(frame)
                if frame['ev'] == 'start':
                    write_frame(conn, {'ev': 'started'}, 1 << 20)
                elif frame['ev'] == 'kill':
                    self.kill_at = time.monotonic()
        except (FrameError, OSError):
            return

    def close(self):
        self.closed.set()
        self.listener.close()
        self.thread.join(JOIN_S)
        for conn in self.conns:
            conn.close()


def test_stopp_reaches_the_broker_and_ends_the_run_within_the_deadline(server):
    """Rule §2, condition 2, on both of the product's pipes: a program that floods the data pipe and a
    broker that never acknowledges. The kill travels on a connection of its own."""
    broker = _Broker(server.control_path)
    stop, flood_over, calls = threading.Event(), threading.Event(), []
    program = code_program.CodeProgram.from_payload(
        json.dumps({'language': 'python', 'files': {'main.py': 'x = 1\n'}}), 'lauf-1', server)

    def flood():
        give_up = time.monotonic() + JOIN_S
        while program._session is None or not broker.frames:
            assert time.monotonic() < give_up
            time.sleep(0.01)
        end = _student(program._session)
        try:
            while not flood_over.is_set():
                calls.append(_call(end, 'counter_get', ['x']))
        except (FrameError, OSError):
            pass
        finally:
            end.close()
    student, _ = _in_thread(flood)
    run, out = _in_thread(lambda: program.execute(_ctx(should_stop=stop.is_set), lambda *a: None))
    give_up = time.monotonic() + JOIN_S
    while len(calls) < 60 and time.monotonic() < give_up:
        time.sleep(0.01)
    assert len(calls) >= 60, 'the program never got going'
    t0 = time.monotonic()
    stop.set()
    run.join(JOIN_S)
    took = time.monotonic() - t0
    flood_over.set()
    student.join(JOIN_S)
    broker.close()
    assert out == [None] and took <= code_program.CODE_STOP_DEADLINE_S + 0.25, took
    assert broker.kill_at is not None and broker.kill_at - t0 <= code_rpc.CODE_RPC_RECV_TIMEOUT_S + SLACK_S
    start, kill = broker.frames
    assert kill == {'ev': 'kill', 'run_id': 'lauf-1'}
    assert start['token'] == program._session.token and start['rpc_pipe'] == program._session.rpc_address


def test_a_stopp_is_not_held_by_a_broker_that_takes_no_connection(server):
    """Every instance of the control pipe in use: the kill gives up within its own bound, and the run
    ends all the same."""
    listener = code_transport.PipeListener(server.control_path, _sddl(), 1)
    taken = code_transport.connect(server.control_path, 1.0)
    program = code_program.CodeProgram('python', {'main.py': ''}, 'lauf-1', server)
    t0 = time.monotonic()
    program.request_stop()
    assert time.monotonic() - t0 <= code_program.CODE_CONTROL_TIMEOUT_S + SLACK_S
    taken.close()
    listener.close()


@only_the_model
def test_a_unix_socket_run_sends_todays_envelope(tmp_path):
    seen = []
    program = code_program.CodeProgram('python', {'main.py': ''}, 'lauf-1', None, control_path='x')
    session = types.SimpleNamespace(token='t', rpc_address=None, mark_over=lambda: None)
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    program._connect_control = lambda: a
    program._await_event = lambda *args: seen.append(read_frame(b, 1 << 20, timeout_s=1.0))
    with pytest.raises(WorkflowError):
        program._drive(_ctx(), lambda *args: None, session)
    b.close()
    assert seen == [{'ev': 'start', 'run_id': 'lauf-1', 'token': 't', 'language': 'python',
                     'files': {'main.py': ''}, 'breakpoints': {}}]


# ══════════════════════════════════════════════════════════════════════════
# the student's Python stub over the run's pipe
# ══════════════════════════════════════════════════════════════════════════

def _stub():
    path = REPO / robot_api.GENERATED_PATHS['python_stub']
    spec = importlib.util.spec_from_file_location('robot_stub_over_a_pipe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _PipeAsFile:
    """Off Windows a pipe's name is an ordinary relative file name: here a symbolic link to a pseudo
    terminal, one duplex stream of bytes like a pipe's client end, relayed to the run's pipe."""

    def __init__(self, session, folder):
        import pty
        import tty
        self.name = folder / session.rpc_address
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.name.symlink_to(os.ttyname(self.slave))
        self.pipe = code_transport.connect(session.listener.address, JOIN_S)
        self.over = threading.Event()
        self.threads = [threading.Thread(target=run, daemon=True) for run in (self._to_the_server, self._to_the_stub)]
        for thread in self.threads:
            thread.start()

    def _to_the_server(self):
        while not self.over.is_set():
            if select.select([self.master], [], [], 0.02)[0]:
                try:
                    self.pipe.sendall(os.read(self.master, 65536))
                except OSError:
                    break
        self.threads[1].join(JOIN_S)
        self.name.unlink(missing_ok=True)
        for fd in (self.slave, self.master):   # this thread alone closes them: the stub reads the end
            os.close(fd)

    def _to_the_stub(self):
        self.pipe.settimeout(0.02)
        while not self.over.is_set():
            try:
                data = _recv(self.pipe, 65536)
            except socket.timeout:
                continue
            if not data:
                self.over.set()
            os.write(self.master, data)
        self.pipe.close()

    def close(self):
        self.over.set()
        self.threads[0].join(JOIN_S)


@pytest.fixture
def student(server, monkeypatch, tmp_path):
    """(stub, session, ctx, connect): the stub with the environment the broker gives it; ``connect`` makes
    the run's pipe reachable under the address (on Windows the pipe's real name reaches it by itself)."""
    logs = []
    ctx = _ctx()
    ctx.log = logs.append
    ctx._test_logs = logs
    session = server.open_run(ctx)
    address = session.listener.address if WINDOWS else session.rpc_address
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('CODE_RPC_SOCKET', address)
    monkeypatch.setenv('CODE_RUN_TOKEN', session.token)
    files = []

    def reachable():
        if not WINDOWS:
            for file in files:
                file.close()
            files.append(_PipeAsFile(session, tmp_path))
    stub = _stub()
    yield stub, session, ctx, reachable
    stub._rpc.close()
    server.close_run(session)
    for file in files:
        file.close()


def test_the_stub_and_the_transport_agree_on_what_a_pipe_is_called():
    stub = _stub()
    assert stub._PIPE_PREFIX == robot_api._PIPE_PREFIX == code_transport.PIPE_PREFIX == '\\\\.\\pipe\\'
    assert stub._PIPE_WAIT_S == robot_api._PIPE_WAIT_S


def test_the_stub_calls_the_robot_over_the_runs_pipe(student):
    stub, session, ctx, reachable = student
    reachable()
    stub.log('Größe über die Pipe')
    stub.counter_reset('Punkte')
    stub.counter_add('Punkte')
    assert stub.counter_get('Punkte') == 1
    assert 'Größe über die Pipe' in ctx._test_logs
    # A frame near the bound goes out in as many writes as the pipe takes, and its refusal comes back.
    with pytest.raises(stub.RobotError) as raised:
        stub.speak('ä' * 30_000)
    assert 'zu lang' in str(raised.value)
    # The robot ends the connection: this call says so, the next one connects again.
    for conn in list(session._conns):
        conn.close()
    with pytest.raises(stub.RobotError) as raised:
        stub.log('verloren')
    assert str(raised.value) == stub._CONNECTION_LOST_DE
    reachable()
    stub.log('wieder da')
    assert 'wieder da' in ctx._test_logs and 'verloren' not in ctx._test_logs


def test_a_frame_goes_out_whole_however_little_one_write_takes():
    stub, taken = _stub(), bytearray()

    class Dripping:
        def write(self, view):
            taken.extend(view[:7])
            return min(7, len(view))
    pipe = stub._Pipe.__new__(stub._Pipe)
    pipe._file = Dripping()
    pipe.sendall(bytes(range(100)))
    assert taken == bytes(range(100))


def test_a_stub_that_finds_every_instance_taken_waits_for_the_next(student, capsys):
    stub, _session, ctx, reachable = student
    reachable()
    opened, real = [], open

    def busy_twice(path, *args, **kwargs):
        opened.append(path)
        if len(opened) < 3:                    # ERROR_PIPE_BUSY through the C runtime
            raise OSError(22, 'Invalid argument', path)
        return real(path, *args, **kwargs)
    stub.open = busy_twice
    stub.log('nach dem Warten')
    assert len(opened) == 3 and 'nach dem Warten' in ctx._test_logs
    # The name itself is gone for a moment when every instance ends at once.
    stub._rpc.close()
    reachable()
    opened.clear()

    def missing_twice(path, *args, **kwargs):
        opened.append(path)
        if len(opened) < 3:
            raise FileNotFoundError(2, 'No such file or directory', path)
        return real(path, *args, **kwargs)
    stub.open = missing_twice
    stub.log('nach der Lücke')
    assert len(opened) == 3 and 'nach der Lücke' in ctx._test_logs
    # …but not for ever, and not at all for a pipe that is closed to it.
    stub._rpc.close()
    stub._PIPE_WAIT_S = 0.2
    for error, most in ((OSError(22, 'busy'), 0.2 + SLACK_S), (FileNotFoundError(2, 'x'), 0.2 + SLACK_S),
                        (PermissionError(13, 'x'), 0.15)):
        def refused(*args, **kwargs):
            raise error
        stub.open = refused
        t0 = time.monotonic()
        with pytest.raises(stub.RobotError) as raised:
            stub.log('x')
        assert str(raised.value) == stub._NO_CONNECTION_DE
        assert time.monotonic() - t0 <= most, error
        # The student reads the sentence; Windows' reason is for the log, which reads stderr.
        [line] = capsys.readouterr().err.splitlines()
        assert line.startswith('the robot\'s pipe does not open: ') and str(error) in line


@pytest.mark.parametrize('address', ['/run/edubotics/code/rpc.sock', '\\\\.\\pipe\\x'])
def test_a_program_out_of_descriptors_reads_that_not_a_lost_robot(address, monkeypatch):
    """The runner allows 64 open files: a program that used them up reads so, on either transport."""
    stub = _stub()

    def full(*args, **kwargs):
        raise OSError(errno.EMFILE, 'Too many open files')
    stub.open = full
    monkeypatch.setattr(stub, 'socket', types.SimpleNamespace(socket=full, AF_UNIX=1, SOCK_STREAM=1))
    monkeypatch.setenv('CODE_RPC_SOCKET', address)
    monkeypatch.setenv('CODE_RUN_TOKEN', 'a' * 32)
    t0 = time.monotonic()
    with pytest.raises(OSError) as raised:
        stub.log('x')
    assert raised.value.errno == errno.EMFILE and time.monotonic() - t0 <= SLACK_S


def test_a_windows_path_reaches_the_robot_with_slashes(monkeypatch):
    """The position of a call in `pkg\\helfer.py` is `pkg/helfer.py` on the wire (CODE_PATH_RE)."""
    stub, sent = _stub(), []
    stub._rpc._sock = types.SimpleNamespace(sendall=lambda data: sent.append(json.loads(data[4:])))
    stub._rpc._read_reply = lambda: {'ok': True}
    stub._rpc.project_root = 'C:\\lauf'
    monkeypatch.setattr(stub, 'os', types.SimpleNamespace(path=ntpath, sep='\\', environ=os.environ))
    code = compile("robot.log('x')", 'C:\\lauf\\pkg\\helfer.py', 'exec')
    exec(code, {'robot': stub})                # noqa: S102 - the student's own line
    assert (sent[0]['f'], sent[0]['l']) == ('pkg/helfer.py', 1)


# ══════════════════════════════════════════════════════════════════════════
# the unedited tests (acceptance (2)), off Windows on the model
# ══════════════════════════════════════════════════════════════════════════

def test_every_module_with_a_unix_socket_is_on_the_list():
    """One that is not is green everywhere but on Windows. A helper's users count too (``lesson_world``)."""
    import conftest_code_transport
    own = {'conftest', 'conftest_code_transport', 'test_code_transport'}
    source = {path.stem: path.read_text(encoding='utf-8') for path in TEST_DIR.glob('*.py') if path.stem not in own}
    opens, more = set(), {name for name, text in source.items() if re.search(r'AF_UNIX|\bCodeRpcServer\(', text)}
    while more - opens:
        opens |= more
        users = re.compile(rf'^\s*(?:import|from) (?:{"|".join(opens)})\b', re.MULTILINE)
        more = {name for name, text in source.items() if users.search(text)}
    assert {name for name in opens if name.startswith('test_')} <= conftest_code_transport.MODULES


@only_the_model
def test_the_unedited_code_rpc_tests_pass_over_pipes():
    """What the Windows leg runs directly: every test module that builds a unix socket, on pipes."""
    import conftest_code_transport
    lessons = 'test_ordinary_lesson'            # minutes long, and only their Python programs open one
    modules = sorted(f'test/{name}.py' for name in conftest_code_transport.MODULES - {lessons})
    if importlib.util.find_spec('pupil_apriltags'):             # they look with the real detector
        modules.append(f'test/{lessons}.py::test_two_threads_of_a_python_program_take_turns')
    code = child_path.with_path(
        'import sys, pytest; sys.exit(pytest.main(sys.argv[1:]))', TEST_DIR, TEST_DIR.parent)
    done = subprocess.run([sys.executable, '-c', code, '-p', 'fake_win_pipes', '-q', '-p', 'no:cacheprovider',
                           '-p', 'no:randomly', *modules],
                          cwd=TEST_DIR.parent, capture_output=True, text=True, timeout=600)
    told = re.search(r'pipes created: (\d+), misuse: (.*)', done.stdout)
    assert done.returncode == 0 and told, done.stdout[-6000:] + done.stderr[-2000:]
    assert int(told[1]) >= 200 and told[2] == '[]', told[0]
    assert not re.search(r'\d+ (skipped|xfailed|deselected)', done.stdout), done.stdout[-500:]


# ══════════════════════════════════════════════════════════════════════════
# what only Windows can answer
# ══════════════════════════════════════════════════════════════════════════

def _spike(name):
    """Spec B's sandbox spikes, read only: how to start a contained process and read a descriptor back.
    C6-03 writes the product's own; until then these are the ones that ran on Windows."""
    folder = str(REPO / 'native' / 'spikes' / 'windows' / 'sandbox')
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import eb_spike_sandbox
    return eb_spike_sandbox.load(name)


@only_windows
def test_the_descriptors_read_back_from_the_pipes():
    """Acceptance (5): GetSecurityInfo's answer (FA is what GA became), and no label among it."""
    read_back, user = _spike('pipes').read_back_sddl, code_transport.current_user_sid()
    data, _ = code_transport.listen_for_run(PACKAGE_SID, 5)
    control = _listener()
    seen = {name: (read_back(pipe._waiting[0]), code_transport._owner_sid(pipe._waiting[0]))
            for name, pipe in (('data', data), ('control', control))}
    data.close()
    control.close()
    # DACL and label alone; the owner is asked for by itself.
    assert seen == {'data': (f'D:P(A;;FA;;;{user})(A;;0x12019b;;;{PACKAGE_SID})', user),
                    'control': (f'D:P(A;;FA;;;{user})', user)}


@only_windows
def test_a_taken_pipe_reaches_open_as_an_error_the_stub_waits_out(record_property):
    """ERROR_PIPE_BUSY has no errno of its own; the stub tries again after everything but these two."""
    listener = _listener(max_instances=1)
    client = code_transport.connect(listener.address, 1.0)
    with pytest.raises(OSError) as raised:
        open(listener.address, 'r+b', buffering=0)
    record_property('busy_pipe', repr(raised.value))
    assert raised.value.errno not in (errno.EACCES, errno.EMFILE)
    client.close()
    listener.close()


@only_windows
def test_a_remote_client_is_rejected(monkeypatch, record_property):
    """Acceptance (5). The PC reaches its own pipes over the network path too; the control, the same pipe
    without the flag, says whether that path works here at all."""
    def over_the_network(flag):
        with monkeypatch.context() as patch:
            if not flag:
                patch.setattr(code_transport, '_PIPE_REJECT_REMOTE_CLIENTS', 0)
            listener = _listener()
        remote = listener.address.replace('\\\\.\\', '\\\\127.0.0.1\\')

        def attempt():
            with open(remote, 'r+b', buffering=0):
                return 'opened'
        thread, out = _in_thread(attempt)
        thread.join(90.0)                      # a network path may take its time to fail
        listener.close()
        return out[0] if out else 'no answer'
    control, refused = over_the_network(flag=False), over_the_network(flag=True)
    record_property('remote_client', f'without the flag: {control!r}; with it: {refused!r}')
    assert isinstance(refused, OSError), (control, refused)


_CONTAINED = """
import _winapi, importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location('robot', sys.argv[1])
robot = importlib.util.module_from_spec(spec)
sys.modules['robot'] = robot
spec.loader.exec_module(robot)
out = {'ctypes': '_ctypes' in sys.modules}
def attempt(name, function):
    try:
        out[name] = function()
    except Exception as exc:
        out[name] = f'{type(exc).__name__}: {exc}'
def opened(path):
    with open(path, 'r+b', buffering=0) as pipe:
        pipe.write(b'hallo')
        return pipe.read(2).decode()
attempt('log', lambda: robot.log('aus dem Container: Größe'))
attempt('counter', lambda: (robot.counter_reset('Punkte'), robot.counter_add('Punkte'),
                            robot.counter_get('Punkte'))[-1])
attempt('instance', lambda: _winapi.CreateNamedPipe(os.environ['CODE_RPC_SOCKET'], 3, 0, 5, 65536, 65536, 0, 0))
for name, path in json.load(open(sys.argv[2], encoding='utf-8')).items():
    attempt(name, lambda: opened(path))
print(json.dumps(out))
"""


@only_windows
def test_the_container_calls_the_robot_over_its_runs_pipe_and_reaches_no_other(monkeypatch, tmp_path, record_property):
    """Acceptance (5) and (6): the shipped stub in an AppContainer opens the run's pipe with the run's token and its
    calls arrive; it can make no instance of that pipe, and neither the control pipe nor the pipe of another container
    lets it in, though it can list both names. Recorded, not judged: the pipe of another run, which has the same
    descriptor."""
    ac, job_module = _spike('appcontainer'), _spike('job')
    profile = 'EduBotics.Test.CodeTransport'
    package_sid, _ = ac.create_profile(profile)
    logs, served, listeners = [], {}, []
    ctx = _ctx()
    ctx.log = logs.append
    monkeypatch.setenv('CODE_PACKAGE_SID', package_sid)
    monkeypatch.setenv('CODE_CONTROL_PIPE', _name())
    server = CodeRpcServer.over_pipes()
    session = server.open_run(ctx)
    try:
        python, _ = ac.prepare_runtime(str(tmp_path), package_sid)
        run_dir = ac.new_run_dir(str(tmp_path), 'lauf', package_sid)
        (Path(run_dir) / 'robot.py').write_bytes((REPO / robot_api.GENERATED_PATHS['python_stub']).read_bytes())
        (Path(run_dir) / 'child.py').write_text(_CONTAINED, encoding='utf-8')
        user = code_transport.current_user_sid()
        data_sddl = code_transport.DATA_PIPE_SDDL.format(user=user, package=package_sid)

        def serve(name, listener):
            listeners.append(listener)
            listener.settimeout(60.0)

            def answer():
                end, _ = listener.accept()
                end.settimeout(10.0)
                served[name] = _recv(end, 64)
                end.sendall(b'ok')
                _recv(end, 1)
                end.close()
            _in_thread(answer)
        control = code_transport.PipeListener(_name(), _sddl(), 4)
        serve('control', control)
        foreign = code_transport.PipeListener(
            _name(), code_transport.DATA_PIPE_SDDL.format(user=user, package=PACKAGE_SID), 4)
        serve('another_container', foreign)
        another = code_transport.PipeListener(_name(), data_sddl, 4)
        serve('another_run', another)
        others = {'control': control.address, 'another_container': foreign.address, 'another_run': another.address}
        (Path(run_dir) / 'others.json').write_text(json.dumps(others), encoding='utf-8')
        job = job_module.Job()
        try:
            done = ac.run_contained(
                [python, '-I', '-X', 'utf8', '-u', os.path.join(run_dir, 'child.py'),
                 os.path.join(run_dir, 'robot.py'), os.path.join(run_dir, 'others.json')],
                cwd=run_dir, sid=package_sid, job=job, timeout_s=60,
                env=ac.contained_env(run_dir, extra={'CODE_RPC_SOCKET': session.rpc_address,
                                                     'CODE_RUN_TOKEN': session.token}))
        finally:
            job.close()
        told = f'error {done.error}, rc {done.rc}, timed out {done.timed_out}, out {done.out!r}, err {done.err!r}'
        lines = [line for line in done.out.splitlines() if line.startswith('{')]
        assert lines, told
        seen = json.loads(lines[-1])
        record_property('contained_open_another_run', str(seen['another_run']))
        assert seen['log'] is None and seen['counter'] == 1, (seen, told)
        assert 'aus dem Container: Größe' in logs
        assert str(seen['instance']).startswith('PermissionError'), seen
        for name in ('control', 'another_container'):
            assert seen[name].startswith('PermissionError') and name not in served, (seen, served)
        assert seen['ctypes'] is False, 'the stub needs no user32, which session 0 refuses a container'
    finally:
        server.close_run(session)
        server.close()
        for listener in listeners:
            listener.close()
        ac.delete_profile(profile)
