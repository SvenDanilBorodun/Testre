#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A model of Windows' named pipes for a host that is not Windows (spec C, C6-02).

``Kernel`` stands in for the two things ``workflow/code_transport.py`` calls:

* ``Kernel.winapi``: CPython's ``_winapi`` (Modules/_winapi.c, 3.13.18), the calls and constants
  the transport uses, with that module's results: ``ReadFile`` / ``WriteFile`` answer
  ``(Overlapped, error)`` and raise for every error but ERROR_IO_PENDING, ``ConnectNamedPipe``
  answers an ``Overlapped`` also for a client that is already there (its event set, its status
  still pending, so only ``GetOverlappedResult(True)`` ends it) and raises ERROR_NO_DATA for one
  that came and left, ``cancel`` of a finished operation does nothing.
* ``Kernel.dll``: ``ctypes.WinDLL`` for the security calls. A function without ``argtypes``
  refuses an integer wider than a C int, and one without ``restype`` cuts its result to 32 bits,
  as ctypes does; every handle and address here is wider than that.

Below them is the pipe driver (NPFS; written against Microsoft's CreateNamedPipeW, ConnectNamedPipe,
ReadFile, CancelIoEx and „Named Pipe Security and Access Rights" pages, and against the driver
ReactOS wrote to Windows' behaviour, drivers/filesystems/npfs):

* a cancelled operation is in flight until the thread that waits on it has met its end;
* a read waits while nothing is there and answers what is there; a write is taken at once while it
  fits the pipe's quota and waits for the reader otherwise, all its bytes readable meanwhile; a
  write cancelled after the reader took a part reports 0 bytes;
* one end's CloseHandle ends the pipe for writes at once, while the other end still reads what was
  written before it, then ERROR_BROKEN_PIPE;
* an instance counts against nMaxInstances until BOTH ends are closed; a client finds
  ERROR_PIPE_BUSY while no instance listens and ERROR_FILE_NOT_FOUND when none exists;
* the first creator fixes the name's security descriptor, type and instance count.

What Windows refuses is refused with its error code. What Windows would NOT notice but is a bug
(a closed or unknown handle used, a handle closed twice, a freed descriptor) goes to
``Kernel.misuse``, which the tests hold empty. ``on_cancel`` runs just before a cancel takes
effect: the operation that completes in that moment.

Loaded as a pytest plugin (``-p fake_win_pipes``) it puts the server suite's unedited code-RPC tests
on this model through ``conftest_code_transport``, on any host.
"""

from __future__ import annotations

import ctypes
import itertools
import re
import threading
import weakref
from collections import deque

INFINITE = 0xFFFFFFFF
USER_SID = 'S-1-5-21-1111111111-2222222222-3333333333-1001'
SESSION = 3
_SID = re.compile(r'S-1(-\d+)+')
_ERRNO = {2: 2, 5: 13, 109: 32, 232: 32}          # PC/errmap.h; every other one is EINVAL


def win_error(code, text=''):
    """What PyErr_SetExcFromWindowsErr raises: the errno's subclass, ``winerror`` set."""
    error = OSError(_ERRNO.get(code, 22), text or f'Win32 error {code}')
    error.winerror = code
    return error


class _Queue:
    """One direction of an instance: written and not yet read, and the reads that wait."""

    def __init__(self, quota):
        self.quota = quota
        self.entries = deque()                     # [bytearray, the waiting write or None]
        self.reads = deque()

    def used(self):
        return sum(len(data) for data, _ in self.entries)


class _Instance:
    def __init__(self, pipe):
        self.pipe = pipe
        self.state = 'listening'                   # listening, connected, closing
        self.connect = None
        self.queues = {'server': _Queue(pipe.quota), 'client': _Queue(pipe.quota)}   # by its reader


class _Pipe:
    def __init__(self, sddl, max_instances, quota):
        self.sddl, self.max_instances, self.quota = sddl, max_instances, quota
        self.instances = []


class _End:
    def __init__(self, instance, side):
        self.instance, self.side = instance, side
        self.peer = 'client' if side == 'server' else 'server'
        self.running = set()


class Overlapped:
    """``_winapi.Overlapped``: the operation, its event and its buffer."""

    def __init__(self, kernel, end, handle, buffer=None, size=0):
        self._kernel, self._end, self._handle = kernel, end, handle
        self.event = kernel.new_handle(weakref.ref(self))
        self._signalled = False
        self._status = None                        # None: in flight; else (bytes, error)
        self._pending = False
        self._cancelled = False
        self.buffer, self.size = buffer, size

    def _wait(self, timeout=None):
        """Until the event is set. A cancel only asks: the operation is in flight until its own thread
        meets its end here."""
        changed = self._kernel.changed
        changed.wait_for(lambda: self._signalled or self._cancelled, timeout)
        if self._cancelled and not self._signalled:
            self._finish(0, 995)                   # ERROR_OPERATION_ABORTED, nothing counted
        return self._signalled

    def _finish(self, moved, error):
        self._status = (moved, error)
        self._signalled = True
        self._end.running.discard(self)
        self._kernel.changed.notify_all()

    def getbuffer(self):
        if self._status is None or self._status[1] not in (0, 995):
            raise ValueError("can't get read buffer before GetOverlappedResult() signals the operation completed")
        return bytes(self.buffer or b'')

    def cancel(self):
        kernel = self._kernel
        with kernel.changed:
            if self._pending:
                kernel.use(self._handle, 'CancelIoEx')
                hook, kernel.on_cancel = kernel.on_cancel, None
                if hook is not None:
                    hook()
                if self._status is None:
                    kernel.withdraw(self)
                    self._cancelled = True
                    kernel.changed.notify_all()
            self._pending = False

    def GetOverlappedResult(self, wait, /):
        kernel = self._kernel
        with kernel.changed:
            if wait:
                self._wait()
            if self._status is None:
                if self._signalled:                # ERROR_PIPE_CONNECTED: the status stays pending
                    return 0, 0
                return 0, 996                      # ERROR_IO_INCOMPLETE
            self._pending = False
            moved, error = self._status
        if error not in (0, 995):
            raise win_error(error)
        return moved, error

    def __del__(self):
        self._kernel.handles.pop(self.event, None)


class _Winapi:
    """The part of CPython's ``_winapi`` the transport uses."""

    ERROR_ACCESS_DENIED, ERROR_BROKEN_PIPE, ERROR_NO_DATA = 5, 109, 232
    ERROR_PIPE_BUSY, ERROR_IO_PENDING, ERROR_OPERATION_ABORTED, ERROR_SEM_TIMEOUT = 231, 997, 995, 121
    FILE_FLAG_FIRST_PIPE_INSTANCE, FILE_FLAG_OVERLAPPED = 0x00080000, 0x40000000
    GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING, NULL = 0x80000000, 0x40000000, 3, 0
    PIPE_ACCESS_DUPLEX, PIPE_WAIT, PIPE_UNLIMITED_INSTANCES = 3, 0, 255
    WAIT_OBJECT_0, WAIT_TIMEOUT = 0, 0x102

    def __init__(self, kernel):
        self._kernel = kernel

    def CreateNamedPipe(self, name, open_mode, pipe_mode, max_instances, out_size, in_size,
                        default_timeout, security_attributes, /):
        kernel = self._kernel
        if not name.startswith('\\\\.\\pipe\\') or len(name) > 256:
            raise win_error(123)                   # ERROR_INVALID_NAME
        if open_mode & ~0x400C0003 or not open_mode & 3 or pipe_mode & ~0xF or not 1 <= max_instances <= 255:
            raise win_error(87)                    # ERROR_INVALID_PARAMETER
        sddl = kernel.descriptor(security_attributes)
        kernel.created.append((name, open_mode, pipe_mode, max_instances, out_size, in_size, sddl))
        with kernel.changed:
            pipe = kernel.pipes.get(name.lower())
            if pipe is not None:
                if USER_SID not in pipe.sddl:
                    raise win_error(5)
                if len(pipe.instances) >= pipe.max_instances:
                    raise win_error(231)
                if open_mode & self.FILE_FLAG_FIRST_PIPE_INSTANCE or max_instances != pipe.max_instances:
                    raise win_error(5)
            else:
                pipe = kernel.pipes[name.lower()] = _Pipe(sddl, max_instances, out_size)
            instance = _Instance(pipe)
            pipe.instances.append(instance)
            kernel.changed.notify_all()
            return kernel.new_handle(_End(instance, 'server'))

    def ConnectNamedPipe(self, handle, overlapped=False):
        assert overlapped is True, 'a synchronous ConnectNamedPipe on an overlapped handle'
        kernel = self._kernel
        with kernel.changed:
            end = kernel.use(handle, 'ConnectNamedPipe')
            state = end.instance.state
            if state == 'closing':
                raise win_error(232)               # the client came and left
            operation = Overlapped(kernel, end, handle)
            if state == 'connected':
                operation._signalled = True
            else:
                operation._pending = True
                end.instance.connect = operation
                end.running.add(operation)
            return operation

    def CreateFile(self, name, access, share, security_attributes, disposition, flags, template, /):
        kernel = self._kernel
        assert disposition == self.OPEN_EXISTING
        kernel.opened.append((name, flags))
        with kernel.changed:
            pipe = kernel.pipes.get(name.lower())
            if pipe is None:
                raise win_error(2)
            if USER_SID not in pipe.sddl:
                raise win_error(5)
            instance = next((i for i in pipe.instances if i.state == 'listening'), None)
            if instance is None:
                raise win_error(231)
            instance.state = 'connected'
            waiting, instance.connect = instance.connect, None
            if waiting is not None:
                waiting._finish(0, 0)
            assert flags & self.FILE_FLAG_OVERLAPPED
            return kernel.new_handle(_End(instance, 'client'))

    def WaitNamedPipe(self, name, timeout, /):
        kernel = self._kernel
        assert type(timeout) is int and 0 < timeout <= INFINITE, '0 is NMPWAIT_USE_DEFAULT_WAIT'
        with kernel.changed:
            def listening():
                pipe = kernel.pipes.get(name.lower())
                return pipe is None or any(i.state == 'listening' for i in pipe.instances)
            if not kernel.changed.wait_for(listening, timeout / 1000.0):
                raise win_error(121)
            if name.lower() not in kernel.pipes:
                raise win_error(2)

    def ReadFile(self, handle, size, overlapped=False):
        assert overlapped is True, 'a synchronous ReadFile on an overlapped handle'
        kernel = self._kernel
        with kernel.changed:
            end = kernel.use(handle, 'ReadFile')
            queue = end.instance.queues[end.side]
            operation = Overlapped(kernel, end, handle, b'', size)
            if end.instance.state == 'listening':
                raise win_error(536)
            if queue.entries:
                kernel.serve(queue, operation)
                return operation, 0
            if end.instance.state == 'closing':
                raise win_error(109)
            queue.reads.append(operation)
            end.running.add(operation)
            operation._pending = True
            return operation, 997

    def WriteFile(self, handle, buffer, overlapped=False):
        assert overlapped is True, 'a synchronous WriteFile on an overlapped handle'
        kernel = self._kernel
        data = bytearray(memoryview(buffer).cast('B'))
        with kernel.changed:
            end = kernel.use(handle, 'WriteFile')
            if end.instance.state != 'connected':
                raise win_error(232 if end.instance.state == 'closing' else 536)
            queue = end.instance.queues[end.peer]
            operation = Overlapped(kernel, end, handle, size=len(data))
            if not data:
                operation._finish(0, 0)            # nothing to read: a byte-mode reader never sees it
                return operation, 0
            queue.entries.append([data, operation])
            end.running.add(operation)
            while queue.reads and queue.entries:
                kernel.serve(queue, queue.reads.popleft())
            kernel.settle(queue)
            if operation._status is not None:
                return operation, 0
            operation._pending = True
            return operation, 997

    def PeekNamedPipe(self, handle, size=0, /):
        kernel = self._kernel
        with kernel.changed:
            end = kernel.use(handle, 'PeekNamedPipe')
            queue = end.instance.queues[end.side]
            if not queue.entries and end.instance.state != 'connected':
                raise win_error(109)
            return queue.used(), 0

    def WaitForSingleObject(self, handle, milliseconds, /):
        kernel = self._kernel
        if type(milliseconds) is not int or not 0 <= milliseconds <= INFINITE:
            raise TypeError(f'a DWORD, not {milliseconds!r}')
        with kernel.changed:
            operation = kernel.use(handle, 'WaitForSingleObject')()
            done = operation._wait(None if milliseconds == INFINITE else milliseconds / 1000.0)
        return self.WAIT_OBJECT_0 if done else self.WAIT_TIMEOUT

    def CloseHandle(self, handle, /):
        kernel = self._kernel
        with kernel.changed:
            end = kernel.use(handle, 'CloseHandle')
            del kernel.handles[handle]
            if isinstance(end, _End):
                kernel.end_closed(end)


class Kernel:
    """The handle table, the pipe names and the security calls (see the module docstring)."""

    def __init__(self):
        self.changed = threading.Condition(threading.RLock())
        self._numbers = itertools.count(0x1_0000_0004, 4)
        self.handles = {}
        self.pipes = {}
        self.created = []
        self.opened = []                           # (name, flags) of every CreateFile
        self.misuse = []
        self.on_cancel = None
        self.descriptors = {}                      # address -> (buffer, sddl or SID text)
        self.last_error = 0
        self.winapi = _Winapi(self)

    # ── handles ────────────────────────────────────────────────────────────
    def new_handle(self, thing):
        number = next(self._numbers)
        self.handles[number] = thing
        return number

    def use(self, handle, call):
        thing = self.handles.get(handle)
        if thing is None:
            self.misuse.append(f'{call} on the closed or unknown handle {handle!r}')
            raise win_error(6)                     # ERROR_INVALID_HANDLE
        return thing

    def pipe_handles(self):
        return sum(isinstance(thing, _End) for thing in self.handles.values())

    # ── the driver ─────────────────────────────────────────────────────────
    def serve(self, queue, read):
        """Give a read what is there, at most its size."""
        taken = bytearray()
        while queue.entries and len(taken) < read.size:
            data, write = queue.entries[0]
            part = data[:read.size - len(taken)]
            taken += part
            del data[:len(part)]
            if not data:
                queue.entries.popleft()
                if write is not None:
                    write._finish(write.size, 0)
        read.buffer = bytes(taken)
        read._finish(len(taken), 0)
        self.settle(queue)

    def settle(self, queue):
        """A write ends as soon as all that is unread up to it fits the quota."""
        waiting = 0
        for entry in queue.entries:
            waiting += len(entry[0])
            if waiting > queue.quota:
                return
            write, entry[1] = entry[1], None
            if write is not None:
                write._finish(write.size, 0)

    def withdraw(self, operation):
        """Take a cancelled operation out of its queue; what the reader took of a write is gone."""
        instance = operation._end.instance
        if instance.connect is operation:
            instance.connect = None
        for queue in instance.queues.values():
            if operation in queue.reads:
                queue.reads.remove(operation)
            queue.entries = deque(entry for entry in queue.entries if entry[1] is not operation)

    def end_closed(self, end):
        if end.running:
            self.misuse.append(f'a handle closed with {len(end.running)} operations in flight')
        instance, pipe = end.instance, end.instance.pipe
        if instance.state == 'connected':
            instance.state = 'closing'
            mine, theirs = instance.queues[end.side], instance.queues[end.peer]
            for _, write in list(mine.entries):
                if write is not None:
                    write._finish(0, 109)
            mine.entries.clear()
            for read in list(theirs.reads):
                read._finish(0, 109)
            theirs.reads.clear()
        else:                                      # listening, or the second end: the instance is gone
            pipe.instances.remove(instance)
            if not pipe.instances:
                self.pipes = {name: p for name, p in self.pipes.items() if p is not pipe}
        self.changed.notify_all()

    # ── the security calls ─────────────────────────────────────────────────
    def allocate(self, text):
        block = ctypes.create_string_buffer(64)
        self.descriptors[ctypes.addressof(block)] = (block, text)
        return ctypes.addressof(block)

    def descriptor(self, address):
        """The SDDL behind the SECURITY_ATTRIBUTES at ``address``."""
        assert type(address) is int and address, 'the default security descriptor admits everyone to read'
        length = ctypes.c_uint32.from_address(address).value
        pointer = ctypes.c_uint64.from_address(address + 8).value
        assert length == 24 and pointer in self.descriptors, (length, pointer)
        assert ctypes.c_int32.from_address(address + 16).value == 0, 'an inheritable pipe handle'
        return self.descriptors[pointer][1]

    def dll(self, name, use_last_error=False):
        assert use_last_error, f'{name}: the last error is only kept with use_last_error'
        return _Dll(self, name)

    def install(self, setattr_):
        """Put this model where ``code_transport`` finds Windows; ``setattr_`` is monkeypatch's."""
        from physical_ai_server.workflow import code_transport
        setattr_(code_transport, '_winapi', self.winapi)
        setattr_(ctypes, 'WinDLL', self.dll, raising=False)
        setattr_(ctypes, 'get_last_error', lambda: self.last_error, raising=False)
        setattr_(ctypes, 'WinError', lambda code=None, text='': win_error(code, text), raising=False)
        code_transport._api.cache_clear()


_DLLS = {
    'kernel32': {'GetCurrentProcess', 'GetCurrentProcessId', 'ProcessIdToSessionId', 'CloseHandle', 'LocalFree',
                 'GetAppContainerNamedObjectPath'},
    'advapi32': {'OpenProcessToken', 'GetTokenInformation', 'ConvertSidToStringSidW', 'ConvertStringSidToSidW',
                 'ConvertStringSecurityDescriptorToSecurityDescriptorW', 'GetSecurityInfo'},
}


class _Dll:
    def __init__(self, kernel, name):
        self._kernel, self._name = kernel, name

    def __getattr__(self, function):
        if function not in _DLLS[self._name]:
            raise AttributeError(f'function {function!r} not found')
        value = _Function(getattr(_Security(self._kernel), function), function)
        setattr(self, function, value)
        return value


class _Function:
    """A ctypes foreign function: its declared types decide what passes."""

    def __init__(self, implementation, name):
        self._implementation, self._name = implementation, name
        self.argtypes, self.restype = None, ctypes.c_int

    def __call__(self, *args):
        if self.argtypes is None:
            if any(isinstance(a, int) and not -2**31 <= a < 2**31 for a in args):
                raise ctypes.ArgumentError(f'{self._name}: int too long to convert')
        elif len(args) != len(self.argtypes):
            raise TypeError(f'{self._name} takes {len(self.argtypes)} arguments, not {len(args)}')
        else:
            for declared, value in zip(self.argtypes, args):
                declared.from_param(value)
        # An out parameter arrives as the variable, every other one as its plain value.
        plain = [a._obj if hasattr(a, '_obj') else a.value if isinstance(a, ctypes._SimpleCData) else a for a in args]
        result = self._implementation(*plain)
        return None if self.restype is None else self.restype(result).value


class _Security:
    def __init__(self, kernel):
        self.kernel = kernel

    def _fail(self, code):
        self.kernel.last_error = code
        return 0

    def _sid(self, address):
        return self.kernel.descriptors[address][1]

    def GetCurrentProcess(self):
        return 2**64 - 1

    def GetCurrentProcessId(self):
        return 4711

    def ProcessIdToSessionId(self, _pid, session):
        session.value = SESSION
        return 1

    def OpenProcessToken(self, process, access, token):
        assert process == 2**64 - 1 and access == 0x0008
        token.value = self.kernel.new_handle('token')
        return 1

    def GetTokenInformation(self, token, information, buffer, size, needed):
        self.kernel.use(token, 'GetTokenInformation')
        assert information == 1                     # TokenUser: a SID_AND_ATTRIBUTES, then the SID
        needed.value = 44
        if buffer is None or size < 44:
            return self._fail(122)
        block = ctypes.addressof(buffer)
        self.kernel.descriptors[block + 16] = (buffer, USER_SID)
        ctypes.c_uint64.from_address(block).value = block + 16
        return 1

    def ConvertSidToStringSidW(self, sid, text):
        block = ctypes.create_unicode_buffer(self._sid(sid))
        self.kernel.descriptors[ctypes.addressof(block)] = (block, 'text')
        text.value = ctypes.addressof(block)
        return 1

    def ConvertStringSidToSidW(self, text, sid):
        if not _SID.fullmatch(text):
            return self._fail(1337)                 # ERROR_INVALID_SID
        sid.value = self.kernel.allocate(text)
        return 1

    def ConvertStringSecurityDescriptorToSecurityDescriptorW(self, text, revision, descriptor, _size):
        if revision != 1 or not re.fullmatch(r'(O:S[-\d]+)?D:P(\(A;;(GA|GRGW|0x[0-9a-f]+);;;S(-\d+)+\))+', text):
            return self._fail(1336)                 # ERROR_INVALID_ACL
        descriptor.value = self.kernel.allocate(text)
        return 1

    def GetSecurityInfo(self, handle, kind, information, owner, group, dacl, sacl, descriptor):
        assert (kind, information) == (6, 1) and group is dacl is sacl is None
        sddl = self.kernel.use(handle, 'GetSecurityInfo').instance.pipe.sddl
        found = re.match(r'O:(S[-\d]+)', sddl)
        descriptor.value = self.kernel.allocate(sddl)
        owner.value = descriptor.value + 32         # inside the descriptor, freed with it
        self.kernel.descriptors[owner.value] = (None, found[1] if found else USER_SID)
        return 0

    def GetAppContainerNamedObjectPath(self, token, sid, length, path, needed):
        assert token is None
        text = 'AppContainerNamedObjects\\' + self._sid(sid)
        needed.value = len(text) + 1
        if path is None or length <= len(text):
            return self._fail(122)
        path.value = text
        return 1

    def LocalFree(self, address):
        if self.kernel.descriptors.pop(address, None) is None:
            self.kernel.misuse.append(f'LocalFree of {address!r}, which is not allocated')
        return None

    def CloseHandle(self, handle):
        self.kernel.winapi.CloseHandle(handle)
        return 1


_plugin_kernel = None


def pytest_configure(config):
    """``-p fake_win_pipes``: every code-RPC test of the run on this model."""
    global af_unix_over_pipes, _plugin_kernel
    from conftest_code_transport import af_unix_over_pipes
    _plugin_kernel = Kernel()
    _plugin_kernel.install(lambda target, name, value, raising=True: setattr(target, name, value))


def pytest_terminal_summary(terminalreporter):
    terminalreporter.line(f'pipes created: {len(_plugin_kernel.created)}, misuse: {_plugin_kernel.misuse}')
