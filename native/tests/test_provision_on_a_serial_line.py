# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One servo swapped through the board as at the bench (spec B, B11): the provisioning tool as a process of its own, on a port that
pyserial and the system open for it, in real time (both legs of the native proof).

What it writes and every refusal is ``robotis_ai_setup/tests/test_native_provision_board.py``'s, on simulated time. Here: nobody
reads the port while openssl waits for a passphrase, and the board talks on a hundred times a second; and a tool that is killed in the
middle. openssl is a stand-in that has the board's own test key sign; ``serial_line`` says what no line can show."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / part) for part in ("devboard", "armlink", "protocol", "firmware/host")]
import reference_paths  # noqa: E402
from edubotics_devboard import armlink_child, children, feetech_sim, serial_line, softboard, softflash  # noqa: E402

JIG_RAW = (1500, 3100, 700, 2600, 3900, 23)
NEW = 4                                  # the joint whose servo is new
TYPES_S = 4.0                            # the passphrase: 400 STATEs that nobody reads
WITHIN_S = 120.0                         # a run takes about 10 s, most of it the passphrase

TOOL = serial_line.SETUP + """
import os, runpy, subprocess, sys, time
os.environ.pop("CI", None), os.environ.pop("GITHUB_ACTIONS", None), os.environ.pop("SUPABASE_URL", None)
desk = {desk!r}
def openssl(argv, **_kw):
    with open(argv[-1], "rb") as fh, open(os.path.join(desk, "asked.part"), "wb") as out:
        out.write(fh.read())
    os.replace(os.path.join(desk, "asked.part"), os.path.join(desk, "asked"))
    while not os.path.exists(os.path.join(desk, "signed")):
        time.sleep(0.05)
    with open(os.path.join(desk, "signed"), "rb") as fh:
        der = fh.read()
    os.remove(os.path.join(desk, "signed"))
    return subprocess.CompletedProcess(argv, 0, der, b"")
subprocess.run = openssl
sys.argv = [{tool!r}, *sys.argv[1:]]
runpy.run_path({tool!r}, run_name="__main__")
"""


@pytest.fixture
def kit(tmp_path):
    """An assembled kit in the jig, one of its servos new, at the far end of a line; ``kit.tool()`` starts the tool."""
    class Kit:
        def __init__(self):
            self.arm = feetech_sim.SimBus(armlink_child.PacedClock())
            for index, sid in enumerate(range(1, 7)):
                self.arm.add_servo(feetech_sim.factory_servo(sid, feetech_sim.V1_MODELS[index], raw=JIG_RAW[index]) if sid == NEW else
                                   feetech_sim.provisioned_servo(sid, index, present=2048))
            self.authority = softflash.new_key()
            image = softflash.make_image(1, authority_key=softflash.raw_public(self.authority))
            self.board = softboard.SoftBoard(self.arm, flash=softflash.SoftFlash(image))
            self.port = armlink_child.WallPort(self.board, timeout=serial_line.IDLE_S)
            self.line = serial_line.Line(self.port)
            self.key = tmp_path / "authority.pem"
            self.key.write_text("no key: openssl's stand-in never opens it\n", encoding="ascii")
            self.tools = []

        def tool(self):
            code = TOOL.format(desk=str(tmp_path), tool=reference_paths.abspath(reference_paths.PROVISION_TOOL))
            self.tools.append(children.start_code(code, "--transport", "board", "--port", self.line.port, "--serial", "V1-0001", "--out",
                                                  tmp_path / "records", "--authority-key", self.key))
            return self.tools[-1]

        def types_the_passphrase(self, tool):
            asked = tmp_path / "asked"
            self.until(tool, asked.exists, "openssl was never asked")
            time.sleep(TYPES_S)
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec
            (tmp_path / "signed.part").write_bytes(self.authority.sign(asked.read_bytes(), ec.ECDSA(hashes.SHA256())))
            asked.unlink()
            os.replace(tmp_path / "signed.part", tmp_path / "signed")

        def until(self, tool, there, what):
            end = time.monotonic() + WITHIN_S
            while not there():
                assert tool.poll() is None and time.monotonic() < end, (what, tool.poll(), tool.said)
                time.sleep(0.01)

        def sent(self):
            """The packets the tool has had the board send."""
            with self.port.lock:
                return sum(frame[1] == "PASSTHROUGH" for frame in self.board.host_frames)

        def finishes(self, tool):
            self.types_the_passphrase(tool)
            assert tool.wait(WITHIN_S) == 0, tool.said
            record = json.loads((tmp_path / "records" / "V1-0001.json").read_text(encoding="utf-8"))
            assert [row["max_torque_limit"] for row in record["safety_readback"]] == [800] * 5 + [150]
            end = time.monotonic() + WITHIN_S
            while self.state() != "limp":            # it has started again by itself, and takes the arm
                assert time.monotonic() < end, self.state()
                time.sleep(0.05)
            assert not any(self.arm.torque(sid) for sid in range(1, 7))

        def state(self):
            with self.port.lock:
                return self.board.view()["state_name"]

    made = Kit()
    yield made
    for tool in made.tools:
        tool.kill()
    made.line.close()
    serial_line.none_broke([made.line])
    made.board.close()


@pytest.mark.stack
def test_the_swap(kit):
    assert kit.state() == "provision_fault"
    tool = kit.tool()
    kit.finishes(tool)
    said = "\n".join(tool.said)
    assert str(kit.key) not in said and "authority.pem" not in said
    assert "[WARNUNG]" not in said, said
    assert [reason for _t, reason in kit.board.resets] == [3]


@pytest.mark.stack
def test_a_tool_that_was_killed(kit):
    """The window closed in the middle: the port is free, the board still waits, and the same command typed again finishes."""
    tool = kit.tool()
    kit.types_the_passphrase(tool)
    kit.until(tool, lambda: kit.sent() > 60, "the tool never came to its sixtieth packet")
    tool.kill()
    time.sleep(1.0)
    assert (kit.state(), kit.board.resets) == ("passthrough", [])
    kit.finishes(kit.tool())
