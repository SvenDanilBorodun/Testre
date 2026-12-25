# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A serial port that did not fail does not read as failed, however busy the arm link's own threads are (spec B, B13a).

pyserial asks Windows for a call's error in a second call. In five hours on GitHub's machine the arm link lost five boards whose
cable nobody had pulled, and what Python leaves between the two calls is the reason (``transport.keep_the_last_error``). It takes
another thread that wants its turn, and a request that has to wait: here every one does. ``tools/last_error.py`` does the asking."""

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
    """Without a second thread it never does; with some it does, and a read that is under way passes for a port that failed."""
    with asking("-", "gap", "bare", busy=0) as alone, asking("-", "gap", "bare") as beside:
        alone, beside = alone(), beside()
    record_property("alone", str(alone))
    record_property("beside others", str(beside))
    assert alone["instead of 997"] == {} and beside["instead of 997"], (alone, beside)
    with asking(line.port, "read", "bare") as bare:
        bare = bare()
    record_property("read", str(bare))
    assert "ReadFile failed" in bare["error"] and bare["request"] == "0x103", bare


@pytest.mark.windows
@pytest.mark.parametrize("what", ["read", "write"])
@pytest.mark.parametrize("on", ["a pipe", "a serial driver of Windows"])
def test_how_often_pyserial_asks_too_late(line, on, what, record_property):
    """What Windows said of each call beside what pyserial's question hears, with and without another thread: for reads and for writes
    that wait. The threads make the difference, and it is always the same: the wait for the own turn that ran out."""
    name = line.port if on == "a pipe" else machine_s_own()
    with asking(name, what, "both", busy=0) as alone:
        alone = alone()
    with asking(name, what, "both") as beside:
        beside = beside()
    record_property("alone", str(alone))
    record_property("beside others", str(beside))
    assert "error" not in alone and "error" not in beside, (alone, beside)
    assert alone["differed"] == {} and beside["differed"], (alone, beside)
    assert all(pair.endswith("pyserial 1460") for pair in beside["differed"]), beside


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


@pytest.mark.stack
def test_the_opener_has_all_that_pyserial_takes_of_ctypes():
    """``keep_the_last_error`` gives ``serialwin32`` a ``ctypes`` of its own, and rebinds each call whose error it asks for."""
    import serial

    source = ast.parse((Path(serial.__file__).parent / "serialwin32.py").read_text("utf-8"))
    taken = {node.attr for node in ast.walk(source) if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "ctypes"}
    opener = ast.parse((product_path.REPO / "native/armlink/edubotics_armlink/transport.py").read_text("utf-8"))
    (given,) = [node for node in ast.walk(opener) if isinstance(node, ast.Call) and ast.unparse(node.func) == "types.SimpleNamespace"]
    assert taken == {keyword.arg for keyword in given.keywords}
