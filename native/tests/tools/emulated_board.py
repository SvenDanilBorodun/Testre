# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board's real firmware image under QEMU, with simulated servos on its bus, as the device at the far end of a
``serial_line.Line`` (``firmware/hat_a/tools/qemu_serve.py`` in the pinned IDF container). Needs Docker and the two flash images
``build.sh --variant prod --scratch-key --flash-images`` leaves in ``build/prod/qemu``:

* ``shipped``: the image as built, byte for byte. This emulator holds the BOOT key's pin low, so that image is stopped for good:
  it comes under power, reads, refuses every motion, and keeps the arm for five minutes after the last heartbeat.
* ``hooked``: the same sources with ``qemu_hooks.c``: the key is a word (``hook("k1")``), and the five minutes are 20 s.
* ``ours``: ``shipped`` with two public keys of the test in the place of the build's, whose private halves nobody has: a board
  that takes an update signed here (``Ours``).

``Board`` asks and never judges. Its three lists have one clock, the container's, and cause stands before effect in it
(``qemu_serve.py``): that is for the order. How long something took is read off the board's own ``board_us``."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import threading

NATIVE = Path(__file__).resolve().parents[2]
HAT = NATIVE / "firmware" / "hat_a"
IMAGES = HAT / "build" / "prod" / "qemu"
SOURCES = ("firmware/core", "firmware/hat_a", "protocol/arm_spec.py", "protocol/bp_schema.py")
# These four tools run beside the image, they are none of it.
NO_SOURCES = {"build", "__pycache__", "fwimage.py", "qemu_board.py", "qemu_serve.py", "qemu_update.py"}
sys.path[:0] = [str(NATIVE / part) for part in ("protocol", "firmware/hat_a/tools")]
import fwbuild  # noqa: E402
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, convert  # noqa: E402

PORT = 5555
ASKED_S = 60.0                   # a boot takes 1 s, up to 30 on an overloaded computer
STATE = {number: name for name, number in wire.ENUMS["kernel_state"].items()}
LATCH = {name: 1 << bit for name, bit in wire.BITS["latch"].items()}
KEY_DOWN, LINK_OK = (1 << wire.BITS["state_flags"][name] for name in ("stop_key_down", "link_ok"))
CODE = {0: "ok", **{code.value: code.name for code in codes.CODES}}
TORQUE, GOALS = 40, 41           # the registers of the torque and of the goal block


def ticks(pose) -> list:
    return [convert.rad_to_tick(q, sign) for q, sign in zip(pose, convert.JOINT_SIGNS)]


def image(name: str) -> Path:
    path = IMAGES / f"{name}.bin"
    newest = max((source.stat().st_mtime, source) for part in SOURCES for source in [NATIVE / part, *(NATIVE / part).rglob("*")]
                 if source.is_file() and source.suffix not in (".md", ".pyc") and not NO_SOURCES & set(source.parts[len(NATIVE.parts):]))
    assert path.exists() and path.stat().st_mtime > newest[0], (
        f"{path} is not there or older than {newest[1]}: native/firmware/hat_a/build.sh --variant prod --scratch-key --flash-images")
    return path


class Ours:
    """The image ``ours``, and what is signed for it: every instruction is the shipped one."""

    def __init__(self) -> None:
        import qemu_update                                    # its reader of images needs the simulated servos' package

        flash = image("shipped").read_bytes()
        app = flash[qemu_update.APP_AT:qemu_update.APP_AT + qemu_update.SLOT]
        built_with = [fwbuild.key_raw((IMAGES.parent / f"{name}_pub.pem").read_bytes()) for name in ("verification", "authority")]
        self._images = qemu_update.Images(app[:qemu_update.fwimage.whole(app)], *built_with)
        self.build = self._images.build
        self.signed = self._images.signed
        self._flash = qemu_update.flash_of(flash, self._images.image(self.build))

    def put(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "ours.bin"
        path.write_bytes(self._flash)
        return path


class Gone(ConnectionError):
    """The emulator itself has ended: no board fails like that, and whoever ended it is not on its line."""


class Board:
    """pyserial-shaped, for ``serial_line.Line``. ``pose``: how the arm lies, limp, in radians."""

    def __init__(self, which: str | Path, pose) -> None:
        path = which if isinstance(which, Path) else image(which)
        self._name = f"board-{secrets.token_hex(6)}"
        arm = json.dumps({"present": ticks(pose)})
        self._process = subprocess.Popen(
            ["docker", "run", "--pull", "never", "--rm", "-i", "--name", self._name, "-p", f"127.0.0.1::{PORT}", "-v", f"{NATIVE}:/src/native:ro",
             "-v", f"{path.parent}:/images:ro", "--entrypoint", "python3", fwbuild.IMAGE, "-B",
             "/src/native/firmware/hat_a/tools/qemu_serve.py", f"/images/{path.name}", arm, str(PORT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._asking = threading.Lock()
        self._errors: list = []
        self._pump = threading.Thread(target=lambda: self._errors.extend(self._process.stderr), daemon=True, name="board-errors")
        self._pump.start()
        self._link = None
        try:
            assert self._answer() == "ready"
            where = subprocess.run(["docker", "port", self._name, str(PORT)], check=True, capture_output=True, text=True).stdout
            self._link = socket.create_connection(("127.0.0.1", int(where.split()[0].rsplit(":", 1)[1])), ASKED_S)
            self._link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._link.settimeout(0.001)
        except BaseException:
            self.close()
            raise

    # ── the far end of the line ────────────────────────────────────────────
    def write(self, data: bytes) -> None:
        self._link.sendall(data)

    def read(self, size: int) -> bytes:
        try:
            data = self._link.recv(size)
        except TimeoutError:
            return b""
        if not data:
            raise self.gone()
        return data

    def close(self) -> None:
        """Without its stdin it ends by itself; the container goes with it."""
        with contextlib.suppress(BrokenPipeError):           # it has ended already
            self._process.stdin.close()
        try:
            self._process.wait(ASKED_S)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", self._name], capture_output=True)
            self._process.kill()
            self._process.wait(ASKED_S)
            raise
        finally:
            self._process.stdout.close()
            self._pump.join(ASKED_S)
            self._process.stderr.close()
            if self._link is not None:
                self._link.close()

    # ── the questions (``qemu_serve.py`` has their words) ──────────────────
    def errors(self) -> str:
        return b"".join(self._errors).decode("utf-8", "replace")[-3000:]

    def gone(self) -> Gone:
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(2.0)
        return Gone(f"the emulator ended: `docker run` says {self._process.poll()} (negative: a signal), its words: {self.errors() or 'none'}")

    def _answer(self):
        assert select.select([self._process.stdout], [], [], ASKED_S)[0], f"the board gave no answer within {ASKED_S:.0f} s: {self.errors()}"
        line = self._process.stdout.readline()
        if not line:
            raise self.gone()
        return json.loads(line)

    def __getattr__(self, what: str):
        if what.startswith("_"):
            raise AttributeError(what)

        def asks(*args):
            with self._asking:
                try:
                    self._process.stdin.write(json.dumps([what, *args]).encode() + b"\n")
                    self._process.stdin.flush()
                except BrokenPipeError:
                    raise self.gone() from None
                return self._answer()
        return asks
