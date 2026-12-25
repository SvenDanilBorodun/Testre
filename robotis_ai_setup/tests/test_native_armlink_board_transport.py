# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's serial transport (spec B, B13a; appendix protocol §4.2; FX-E3).

pyserial is not installed where these run (CI): the opening recipe is proven against a stand-in ``serial``
module that records every step, and the transport and the board client must import without it.
"""

from __future__ import annotations

import ast
import ctypes
import os
import queue
import subprocess
import sys
import threading
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_ARMLINK = os.path.join(_REPO, "native", "armlink")
for _p in (os.path.join(_REPO, "native", "protocol"), _ARMLINK):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import leader_bus as lb  # noqa: E402
from edubotics_armlink import transport as T  # noqa: E402
from edubotics_armlink.clock import FakeClock  # noqa: E402


class RecordingSerial:
    """pyserial's ``Serial`` as a log of what was done to it, in order."""

    instances = []

    def __init__(self, url=None, do_not_open=False):
        object.__setattr__(self, "steps", [] if url is None else [("url", url, do_not_open)])
        object.__setattr__(self, "fail", None)
        RecordingSerial.instances.append(self)

    def __setattr__(self, name, value):
        self.steps.append((name, value))
        object.__setattr__(self, name, value)

    def open(self):
        self.steps.append(("open",))
        if self.fail is not None:
            raise self.fail


ASKED_ABOUT = ("CreateFile", "SetCommState", "ReadFile", "WriteFile", "GetOverlappedResult", "ClearCommError")


def windows_part():
    """``(serial.win32, serial.serialwin32)`` as far as the opener touches them. The names and the types are such as Windows' own
    library takes: on Windows most tests here ask that one."""
    calls = {name: types.SimpleNamespace(__name__="CreateFileW" if name == "CreateFile" else name, argtypes=[ctypes.c_void_p] * n,
                                         restype=ctypes.c_long) for n, name in enumerate(ASKED_ABOUT, 1)}
    return types.SimpleNamespace(**calls, GetLastError=None, CloseHandle="untouched"), types.SimpleNamespace(ctypes=None)


def fake_serial_module(fail=None):
    module = types.ModuleType("serial")
    module.win32, module.serialwin32 = windows_part()        # there on every system, or only Windows would miss it
    RecordingSerial.instances = []

    def make(*_a, **_k):
        ser = RecordingSerial()
        object.__setattr__(ser, "fail", fail)
        return ser

    def for_url(url, do_not_open=False):
        ser = RecordingSerial(url, do_not_open)
        object.__setattr__(ser, "fail", fail)
        return ser

    module.Serial = make
    module.serial_for_url = for_url
    return module


class OnWindows:
    """The same tests once more where the system says it is Windows, on every system. Twice a line for Windows alone met a stand-in
    made on a Mac in this file, and was red there only."""

    def setUp(self):
        self.opened = []

        class Library(dict):
            def __missing__(self, name):
                return types.SimpleNamespace(kept=name)
        for name, stands_in in (("WinDLL", lambda name, **how: self.opened.append((name, how)) or Library()),
                                ("get_last_error", lambda five=5: five), ("WinError", lambda code=None: OSError(f"error {code}"))):
            self.enterContext(mock.patch.object(T.ctypes, name, stands_in, create=True))
        self.enterContext(mock.patch.object(sys, "platform", "win32"))
        super().setUp()


class OpenRecipe(unittest.TestCase):
    def test_dtr_and_rts_are_deasserted_before_the_port_is_named_and_opened(self):
        with mock.patch.dict(sys.modules, {"serial": fake_serial_module()}):
            transport = T.open_serial("COM7")
        steps = RecordingSerial.instances[0].steps
        names = [s[0] for s in steps]
        self.assertEqual(names[:3], ["dtr", "rts", "port"])
        self.assertEqual(steps[0], ("dtr", False))
        self.assertEqual(steps[1], ("rts", False))
        self.assertEqual(steps[2], ("port", "COM7"))
        self.assertEqual(names[-1], "open")
        self.assertIn(("exclusive", True), steps)
        self.assertIn(("baudrate", T.LINK_BAUD), steps)
        self.assertIn(("timeout", T.READ_TIMEOUT_S), steps)
        self.assertNotIn(("dtr", True), steps)
        self.assertNotIn(("rts", True), steps)
        self.assertIs(transport.port, RecordingSerial.instances[0])

    def test_a_feetech_bus_opens_at_one_megabaud(self):
        with mock.patch.dict(sys.modules, {"serial": fake_serial_module()}):
            T.open_serial("COM8", T.FEETECH_BAUD)
        self.assertIn(("baudrate", 1_000_000), RecordingSerial.instances[0].steps)

    def test_a_socket_url_is_opened_through_serial_for_url(self):
        with mock.patch.dict(sys.modules, {"serial": fake_serial_module()}):
            T.open_serial("socket://127.0.0.1:5000")
        steps = RecordingSerial.instances[0].steps
        self.assertEqual(steps[0], ("url", "socket://127.0.0.1:5000", True))
        self.assertNotIn("port", [s[0] for s in steps])
        self.assertEqual(steps[-1], ("open",))

    def test_a_port_held_by_another_program_is_port_busy(self):
        windows = OSError("could not open port 'COM7': PermissionError(13, 'Access is denied.', None, 5)")
        posix = OSError(11, "Could not exclusively lock port /dev/ttyACM0: [Errno 11] Resource unavailable")
        german = OSError("could not open port 'COM7': PermissionError(13, 'Zugriff verweigert', None, 5)")
        for error in (windows, german, posix):
            with self.subTest(error=str(error)):
                with mock.patch.dict(sys.modules, {"serial": fake_serial_module(fail=error)}):
                    with self.assertRaises(T.PortBusy):
                        T.open_serial("COM7")

    def test_any_other_open_failure_stays_what_it_was(self):
        """A driver that hangs is a PermissionError to Python as well: no program and no other account holds that port."""
        missing = "could not open port 'COM9': FileNotFoundError(2, 'The system cannot find the file')"
        hangs = ("Cannot configure port, something went wrong. Original message: "
                 "PermissionError(13, 'A device attached to the system is not functioning.', None, 31)")
        unknown = "could not open port 'COM9': PermissionError(13, 'Das Gerät erkennt den Befehl nicht.', None, 22)"
        for said in (missing, hangs, unknown):
            with self.subTest(said), mock.patch.dict(sys.modules, {"serial": fake_serial_module(fail=OSError(said))}):
                with self.assertRaises(OSError) as caught:
                    T.open_serial("COM9")
                self.assertNotIsInstance(caught.exception, T.PortBusy)


class OpenRecipeOnWindows(OnWindows, OpenRecipe):
    def test_pyserial_asks_for_the_error_that_was_kept(self):
        """Each call whose error it asks for goes to the library that keeps one, with the types it had, and the question to that copy;
        ``native/tests/test_windows_last_error.py`` holds the list to pyserial's source, and shows on the machine itself why."""
        serial = fake_serial_module()
        with mock.patch.dict(sys.modules, {"serial": serial}):
            with mock.patch.object(sys, "platform", "linux"):
                T.open_serial("COM7")
                self.assertEqual(self.opened, [], "nothing of it anywhere else")
            T.open_serial("COM7")
            T.open_serial("COM8")
        self.assertEqual(self.opened, [("kernel32", {"use_last_error": True})], "once, however often a port is opened")
        for name, was in vars(windows_part()[0]).items():
            if name in ASKED_ABOUT:
                self.assertEqual(vars(getattr(serial.win32, name)), {"kept": was.__name__, "argtypes": was.argtypes, "restype": was.restype})
        self.assertEqual((serial.win32.GetLastError(), serial.win32.CloseHandle, str(serial.serialwin32.ctypes.WinError())),
                         (5, "untouched", "error 5"))


class NoPyserialNeeded(unittest.TestCase):
    MODULES = ("__init__", "transport", "board_client", "clock")

    def test_serial_is_imported_only_inside_open_serial(self):
        for name in self.MODULES:
            path = os.path.join(_ARMLINK, "edubotics_armlink", name + ".py")
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in tree.body:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    roots = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else \
                        [(node.module or "").split(".")[0]]
                    self.assertNotIn("serial", roots, f"{name}.py imports pyserial at module level")

    def test_the_modules_import_without_pyserial(self):
        paths = [os.path.join(_REPO, "native", "protocol"), _ARMLINK]
        code = (f"import sys; sys.path[:0] = {paths!r}; sys.modules['serial'] = None; "
                "import edubotics_armlink.board_client, edubotics_armlink.transport, edubotics_armlink.clock")
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)


class OnePlaceForEveryCallOnAPort(unittest.TestCase):
    """A call made elsewhere, or beside ``_told``, fails in its driver's own words, and nobody who waits for an OSError hears it."""

    OF_A_PORT = {"port", "in_waiting", "reset_input_buffer", "reset_output_buffer", "flush", "dtr", "rts", "baudrate"}

    def test_nobody_else_touches_a_port(self):
        folder = os.path.dirname(T.__file__)
        found = []
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py") and name != "transport.py":
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    found += [(name, node.lineno, node.attr) for node in ast.walk(ast.parse(fh.read()))
                              if isinstance(node, ast.Attribute) and node.attr in self.OF_A_PORT]
        self.assertEqual(found, [])

    def test_the_transport_makes_each_through_told(self):
        with open(T.__file__, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        (transport,) = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Transport"]
        told = {id(part) for call in ast.walk(transport) if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_told"
                for argument in call.args for part in ast.walk(argument)}
        beside = [ast.unparse(node) for node in ast.walk(transport) if isinstance(node, ast.Attribute)
                  and ast.unparse(node.value) == "self.port" and id(node) not in told]
        self.assertEqual(beside, ["self.port.baudrate"], "the rate it has, which asks no port")


class OneWriter(unittest.TestCase):
    """Review CI-21 for the serial side: the board client writes the port in exactly one place, and that
    place holds a lock of its own, so the reader thread's re-sends and the engine-side calls never write
    at the same time (pyserial's Windows write shares one OVERLAPPED structure per port)."""

    def test_the_port_is_written_in_one_place_under_its_own_lock(self):
        path = os.path.join(_ARMLINK, "edubotics_armlink", "board_client.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        writes = []
        for func in ast.walk(tree):
            if not isinstance(func, ast.FunctionDef):
                continue
            for node in ast.walk(func):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "write" and ast.unparse(node.func.value) == "self._transport"):
                    writes.append((func, node))
        self.assertEqual(len(writes), 1, "one write path")
        func, call = writes[0]
        self.assertEqual(func.name, "_send")
        guarded = [w for w in ast.walk(func) if isinstance(w, ast.With)
                   and any(ast.unparse(item.context_expr) == "self._write_lock" for item in w.items)
                   and any(node is call for node in ast.walk(w))]
        self.assertTrue(guarded, "the write happens inside `with self._write_lock`")
        port_uses = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "port"
                     and ast.unparse(n.value) == "self._transport"]
        self.assertEqual(port_uses, [], "nothing reaches around the transport to its port")


class Port:
    """A pyserial-shaped port on a FakeClock: ``read`` returns what was queued, at its clock time."""

    def __init__(self, clock):
        self.clock = clock
        self.chunks = []
        self.baudrate = T.LINK_BAUD
        self.dtr = False
        self.rts = False
        self.assignments = 0
        self.lines = []

    def __setattr__(self, name, value):
        if name in ("dtr", "rts") and "lines" in self.__dict__:
            self.lines.append((name, value, self.clock.monotonic_ns()))
        if name == "baudrate" and "assignments" in self.__dict__:
            object.__setattr__(self, "assignments", self.assignments + 1)
        object.__setattr__(self, name, value)

    @property
    def in_waiting(self):
        return len(self.chunks[0][1]) if self.chunks else 0

    def read(self, size=1):
        if not self.chunks:
            self.clock.advance(T.READ_TIMEOUT_S)
            return b""
        at_ns, data = self.chunks.pop(0)
        self.clock.now_ns = max(self.clock.now_ns, at_ns)
        return data


class TermiosError(Exception):
    """As ``termios.error``: no OSError."""


class TransportOnAPort(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock(1_000_000_000)
        self.port = Port(self.clock)
        self.transport = T.Transport(self.port, self.clock)

    def test_the_arrival_stamp_is_the_clock_when_the_read_returned(self):
        self.port.chunks.append((1_250_000_000, b"\x01\x02"))
        self.assertEqual(self.transport.read_chunk(), (b"\x01\x02", 1_250_000_000))
        self.assertEqual(self.transport.read_chunk(), (b"", 1_260_000_000))

    def test_a_port_that_fails_says_so_by_an_oserror_whatever_its_driver_calls_it(self):
        """Every call on a port. Linux' answer to the flush of a pulled one is a ``termios.error``; a port that another thread has
        closed has no number any more, a TypeError, and on Windows nothing to wait on, an AttributeError. None of them is an
        OSError, and what the arm link waits for is one. The error stands in for ``termios``', which Windows has not."""
        foreign = [TermiosError(5, "Input/output error"), TypeError("argument must be an int, or have a fileno() method"),
                   AttributeError("'NoneType' object has no attribute 'hEvent'")]
        self.enterContext(mock.patch.object(T, "_termios_error", TermiosError))
        for error in foreign:
            class Pulled:
                baudrate = property(lambda self: 9600, mock.Mock(side_effect=error))
                in_waiting = property(mock.Mock(side_effect=error))
                dtr = rts = property(lambda self: False, mock.Mock(side_effect=error))
                read = write = reset_input_buffer = close = mock.Mock(side_effect=error)
            transport = T.Transport(Pulled(), self.clock)
            bus = lb.LeaderBus(transport, clock=self.clock)
            for name, call in (("write", lambda: transport.write(b"x")), ("read", transport.read_chunk), ("the rate", lambda: transport.set_baudrate(T.LINK_BAUD)),
                               ("the pulse", transport.en_pulse), ("close", transport.close), ("a question of the leader", lambda: bus.ping(11))):
                ours = not isinstance(error, TermiosError)       # or may be: a wrong call looks the same, so the log says where
                with self.subTest(name, error=type(error).__name__):
                    with self.assertRaises(OSError) as told, (
                            self.assertLogs if ours else self.assertNoLogs)("edubotics_armlink.transport", "WARNING") as logged:
                        call()
                    self.assertIs(told.exception.__cause__, error)
                    self.assertIn(str(error.args[-1])[:20], str(told.exception))
                    if ours:
                        self.assertIn("Traceback", logged.output[0])

    def test_an_opening_that_fails_so_too(self):
        failing = fake_serial_module(fail=TermiosError(5, "Input/output error"))
        with mock.patch.object(T, "_termios_error", TermiosError), mock.patch.dict(sys.modules, {"serial": failing}):
            with self.assertRaises(OSError) as told:
                T.open_serial("COM7")
        self.assertNotIsInstance(told.exception, T.PortBusy)

    def test_the_error_is_the_system_s_own(self):
        try:
            from termios import error
        except ImportError:                         # Windows: pyserial has no other there
            error = OSError
        self.assertIs(T._termios_error, error)

    def test_the_en_pulse_holds_rts_100_ms_with_dtr_deasserted(self):
        self.transport.en_pulse()
        t0 = 1_000_000_000
        self.assertEqual(self.port.lines, [("dtr", False, t0), ("rts", True, t0), ("rts", False, t0 + 100_000_000)])

    def test_the_baud_rate_changes_per_step_and_only_when_it_differs(self):
        self.transport.set_baudrate(T.FEETECH_BAUD)
        self.transport.set_baudrate(T.FEETECH_BAUD)
        self.assertEqual(self.port.baudrate, 1_000_000)
        self.assertEqual(self.port.assignments, 1)
        self.transport.set_baudrate(T.LINK_BAUD)
        self.assertEqual(self.port.baudrate, 2_000_000)


class TransportOnAPortOnWindows(OnWindows, TransportOnAPort):
    pass


class QueuePort:
    """A port a test feeds from another thread; a read waits at most its timeout for the first chunk."""

    def __init__(self):
        self.q = queue.Queue()
        self.timeout = T.READ_TIMEOUT_S
        self.closed = False

    @property
    def in_waiting(self):
        return 0

    def read(self, size=1):
        try:
            item = self.q.get(timeout=self.timeout)
        except queue.Empty:
            return b""
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


class ReaderRealThread(unittest.TestCase):
    """The one class with a real thread (FX-E3): it asserts order and hand-over, never a time bound."""

    def test_the_reader_hands_over_every_chunk_in_order_and_reports_a_broken_port_once(self):
        port = QueuePort()
        transport = T.Transport(port)
        chunks, errors, broke = [], [], threading.Event()
        transport.start_reader(lambda data, at: data and chunks.append((data, at)),
                               lambda exc: (errors.append(exc), broke.set()))
        for k in range(5):
            port.q.put(bytes([k + 1]))
        port.q.put(OSError("unplugged"))
        self.assertTrue(broke.wait(10), "the reader reported the broken port")
        transport.close()
        self.assertEqual([data for data, _at in chunks], [bytes([k + 1]) for k in range(5)])
        stamps = [at for _data, at in chunks]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(errors), 1)
        self.assertTrue(port.closed)

    def test_stop_ends_the_thread(self):
        port = QueuePort()
        transport = T.Transport(port)
        transport.start_reader(lambda data, at: None, lambda exc: None)
        thread = transport._thread
        transport.stop_reader()
        thread.join(10)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
