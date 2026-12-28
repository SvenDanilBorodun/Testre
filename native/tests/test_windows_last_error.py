# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A serial port that did not fail does not read as failed, however busy the arm link's own threads are (spec B, B13a).

pyserial asks Windows for a call's error in a second call. When Python gives another thread its turn between the two, the answer is
another one: in run 51708014488, beside three threads that always want theirs, of 2 235 reads and 261 079 writes that had to wait 472
heard 0 or 1460 („timeout“) where Windows had said 997 („under way“); alone, none in twelve million. 0 does no harm there, pyserial waits
for the request all the same. 1460 is „WriteFile failed“, one write in 33 000, and the arm link gives up a port in which nothing is
wrong. In the arm link itself, whose threads mostly rest, two of 426 825 reads in an hour of lessons heard it (run 51711322205). ``tools/last_error.py`` does the asking."""

from __future__ import annotations

import ast
import contextlib
import json
import os
from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402

sys.path.append(str(product_path.REPO / "native" / "devboard"))
from edubotics_devboard import children, serial_line  # noqa: E402

FOR_S, BUSY = 15.0, 3
ASKS = product_path.CODE + serial_line.SETUP + f"\nimport runpy; runpy.run_path({str(TOOLS / 'last_error.py')!r}, run_name='__main__')"


class Silent:
    """A device that says nothing and takes everything."""

    def read(self, size):
        return b""

    def write(self, data):
        pass


@contextlib.contextmanager
def asking(name, what, how, busy=BUSY, seconds=FOR_S, baud=115_200):
    """``(the program, how to get what it saw)``."""
    child = children.start_code(ASKS, name, baud, what, how, busy, seconds)
    until = time.monotonic() + 60
    while what != "gap" and "open" not in child.said:
        assert child.poll() is None and time.monotonic() < until, child.said
        time.sleep(0.01)

    def saw() -> dict:
        assert child.wait(4 * seconds + 30) == 0, child.said
        until = time.monotonic() + 10                        # its last line may still be on the way
        while not (child.said and child.said[-1].startswith("{")):
            assert time.monotonic() < until, child.said
            time.sleep(0.01)
        return json.loads(child.said[-1])
    try:
        yield saw
    finally:
        child.kill()


@pytest.fixture
def line():
    line = serial_line.Line(Silent())
    yield line
    line.close()
    assert line.failed is None


def machine_s_own() -> str:
    """GitHub's runner has a 16550 of its virtual machine, nobody at the other end; as ``test_the_machine_s_own_port``."""
    from serial.tools import list_ports

    if "EDUBOTICS_PROOF_USER" not in os.environ:
        pytest.skip("it writes to a serial port: on the proof's own machine alone")
    names = [port.device for port in list_ports.comports() if port.vid is None]
    if not names:
        pytest.skip("this machine has no serial port of its own")
    return names[0]


@pytest.mark.windows
def test_the_reason_gets_lost_between_two_calls(record_property):
    """Without a second thread never; with some it does. Should this test find it no more, CPython has closed the gap and
    ``transport.keep_the_last_error`` may go."""
    with asking("-", "gap", "bare", busy=0) as alone, asking("-", "gap", "bare") as beside:
        alone, beside = alone(), beside()
    for name, saw in (("alone", alone), ("beside others", beside)):
        record_property(name, str(saw))
    assert alone["instead of 997"] == {} and beside["instead of 997"], (alone, beside)


@pytest.mark.windows
@pytest.mark.parametrize("how, fails", [("bare between", True), ("kept between", False)])
def test_a_reason_that_got_lost_is_a_failed_write_to_pyserial_and_none_to_the_arm_link(line, how, fails, record_property):
    """Lost behind every write, and not when it happens to be: in 120 s of waiting for it, 16 014 writes, it once did not come."""
    with asking(line.port, "write", how, busy=0, seconds=5.0) as saw:
        saw = saw()
    record_property(how, str(saw))
    assert ("WriteFile failed" in saw.get("error", "")) is fails and (fails or "error" not in saw and saw["calls"] > 5), saw


@pytest.mark.windows
@pytest.mark.parametrize("what", ["read", "write"])
def test_a_request_that_waits_is_no_failure(line, what, record_property):
    """The writes would fail here without the kept error, about five times; a read heard only the harmless 0 so far, and shows that
    nothing is lost by it."""
    with asking(line.port, what, "kept") as kept:
        kept = kept()
    record_property("kept", str(kept))
    assert "error" not in kept and kept["calls"] > 50, kept


@pytest.mark.windows
@pytest.mark.parametrize("what", ["read", "write"])
def test_nor_on_a_serial_driver_of_windows_itself(what, record_property):
    with asking(machine_s_own(), what, "kept") as kept:
        kept = kept()
    record_property("kept", str(kept))
    assert "error" not in kept and kept["calls"] > 50, kept


@pytest.mark.windows
@pytest.mark.parametrize("what", ["read", "write"])
@pytest.mark.parametrize("how", ["bare", "kept"])
def test_a_cable_that_is_pulled_is_found_at_once(line, what, how, record_property):
    """Beside the same threads: a real failure is never taken for a request that is under way, and is found as fast as before."""
    with asking(line.port, what, how, busy=0 if how == "bare" else BUSY) as kept:
        time.sleep(1.0)
        pulled = time.monotonic()
        line.pull()
        kept = kept()
    record_property("after s", str(kept.get("at", 0.0) - pulled))
    assert "error" in kept and 0 <= kept["at"] - pulled < 1.0, (kept, pulled)


@pytest.mark.windows
def test_a_failure_nobody_hears_is_waited_for_in_vain(line, record_property):
    """The gap the other way round. A write after the cable was pulled fails at once; heard as 0, it is „done“ for pyserial, which then
    waits for a request that never began, whatever its time limit: the arm link would hang with the board's lock in its hand. With the
    kept error the same write says so."""
    for how, found in (("deaf", False), ("kept", True)):
        child = children.start_code(ASKS, line.port, 115_200, "now and then", how, 0, FOR_S)
        try:
            until = time.monotonic() + 60
            while "open" not in child.said:
                assert child.poll() is None and time.monotonic() < until, child.said
                time.sleep(0.01)
            time.sleep(0.5)
            line.pull()
            time.sleep(5.0)                                  # its time limit is one second
            record_property(how, str((child.poll(), child.said[-1])))
            assert (child.poll() == 0 and "WriteFile failed" in child.said[-1]) == found, child.said
            assert found or child.poll() is None, child.said
        finally:
            child.kill()
            line.plug()


def reasons_asked_for(source: str, functions: set) -> set:
    """The calls into Windows whose error ``source`` asks for: before each question, the last call in the same function."""
    asked = set()
    for scope in (node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)):
        calls = sorted((node.lineno, node.col_offset, ast.unparse(node.func)) for node in ast.walk(scope) if isinstance(node, ast.Call))
        last = None
        for _line, _column, name in calls:
            if name in ("win32.GetLastError", "ctypes.WinError"):
                asked.add(last)
            elif name.startswith("win32.") and name[6:] in functions:
                last = name[6:]
    return asked


@pytest.mark.depsfree
def test_a_question_behind_one_more_call_is_seen():
    source = ("def f():\n    if not win32.GetCommState(1):\n        raise X(ctypes.WinError())\n    n = win32.DWORD()\n"
              "    ok = win32.WriteFile(n)\n    if not ok and win32.GetLastError() != 997:\n        raise X(ctypes.WinError())\n")
    assert reasons_asked_for(source, {"GetCommState", "WriteFile", "ReadFile"}) == {"GetCommState", "WriteFile"}


@pytest.mark.stack
def test_the_opener_has_all_that_pyserial_asks_for():
    """Every call whose error ``serialwin32`` asks for keeps one, and it finds in its own ``ctypes`` all that it takes. A call that is
    forgotten would be worse than before: the question goes to an old copy, and a real error reads as „under way“. Red with a new
    pyserial: look at its questions, and at the ways it imports what they are asked with."""
    import serial

    folder = Path(serial.__file__).parent
    source, windows = ((folder / name).read_text("utf-8") for name in ("serialwin32.py", "win32.py"))
    opener = ast.parse((product_path.REPO / "native/armlink/edubotics_armlink/transport.py").read_text("utf-8"))
    (keeps,) = [node for node in ast.walk(opener) if isinstance(node, ast.FunctionDef) and node.name == "keep_the_last_error"]
    functions = {target.id for node in ast.walk(ast.parse(windows)) if isinstance(node, ast.Assign)
                 for target in node.targets if isinstance(target, ast.Name) and target.id[0].isupper()}
    kept = {node.attr for node in ast.walk(keeps) if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
            and ast.unparse(node.value) == "win32"}
    types = {"DWORD", "COMSTAT", "OVERLAPPED", "DCB", "COMMTIMEOUTS"}
    assert reasons_asked_for(source, functions - types) == kept - {"GetLastError"}
    (given,) = [node for node in ast.walk(keeps) if isinstance(node, ast.Call) and ast.unparse(node.func) == "types.SimpleNamespace"]
    taken = {node.attr for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "ctypes"}
    assert taken == {keyword.arg for keyword in given.keywords}
    ways = {ast.unparse(node) for node in ast.walk(ast.parse(source)) if isinstance(node, (ast.Import, ast.ImportFrom))}
    assert {way for way in ways if "ctypes" in way or "win32" in way} == {"import ctypes", "from serial import win32"}, ways
