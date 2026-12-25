# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A serial port that did not fail does not read as failed, however busy the arm link's own threads are (spec B, B13a).

pyserial asks Windows for a call's error in a second call. When Python gives another thread its turn between the two, the answer is
another one: in run 51708014488, beside three threads that always want theirs, of 2 235 reads and 261 079 writes that had to wait 472
heard 0 or 1460 („timeout“) where Windows had said 997 („under way“); alone, none in twelve million. 0 does no harm there, pyserial waits
for the request all the same. 1460 is „WriteFile failed“, one write in 33 000, and the arm link gives up a port in which nothing is
wrong. ``tools/last_error.py`` does the asking."""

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
def test_the_reason_gets_lost_between_two_calls(line, record_property):
    """Without a second thread never; with some it does, and pyserial as it is calls a write that is under way a failure. Should this
    test find neither any more, CPython or pyserial has closed the gap and ``transport.keep_the_last_error`` may go."""
    with asking("-", "gap", "bare", busy=0) as alone, asking("-", "gap", "bare") as beside:
        alone, beside = alone(), beside()
    with asking(line.port, "write", "bare", seconds=120.0) as bare:
        bare = bare()
    for name, saw in (("alone", alone), ("beside others", beside), ("a write", bare)):
        record_property(name, str(saw))
    assert alone["instead of 997"] == {} and beside["instead of 997"], (alone, beside)
    assert "WriteFile failed" in bare.get("error", ""), bare


@pytest.mark.windows
@pytest.mark.parametrize("what", ["read", "write"])
def test_a_request_that_waits_is_no_failure(line, what, record_property):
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


@pytest.mark.stack
def test_the_opener_has_all_that_pyserial_takes_of_ctypes():
    """``keep_the_last_error`` gives ``serialwin32`` a ``ctypes`` of its own, and rebinds each call whose error it asks for."""
    import serial

    source = ast.parse((Path(serial.__file__).parent / "serialwin32.py").read_text("utf-8"))
    taken = {node.attr for node in ast.walk(source) if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "ctypes"}
    opener = ast.parse((product_path.REPO / "native/armlink/edubotics_armlink/transport.py").read_text("utf-8"))
    (given,) = [node for node in ast.walk(opener) if isinstance(node, ast.Call) and ast.unparse(node.func) == "types.SimpleNamespace"]
    assert taken == {keyword.arg for keyword in given.keywords}
