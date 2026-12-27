# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A soft board that takes updates, and a host that speaks the update frame by frame (spec B, B10; dev/CI only).

``UpdateRig`` boots build 1 from a ``SoftFlash`` whose images carry throwaway keys made here, in memory. Its methods send
one command and answer the ACK as ``(code name, detail)``; nothing is retried, so a test sees every refusal. The host that
does it right is the arm link's ``dfu.py``: ``LinkUpdateRig`` is that whole way, the engine's client, the pipe, the arm link
and such a board on one time line.
"""

from __future__ import annotations

import hashlib

from . import feetech_sim as fs
from . import softflash as F
from .rig import HOME, NAME_OF_CODE, Rig
from .teleop_rig import TeleopRig

CHUNK = 512


class UpdateRig(Rig):
    """One arm whose board runs build ``build`` and can take another one."""

    def __init__(self, bus=None, *, build=1, variant=1, host_kind=1, image=None, torque=False, **board):
        self.key, self.authority, self.stranger = F.new_key(), F.new_key(), F.new_key()
        first = self.image(build, variant=variant) if image is None else image
        self.flash = F.SoftFlash(first)
        bus = bus if bus is not None else fs.v1_arm(present=HOME, torque=torque, gravity=False)
        super().__init__(bus, variant=variant, flash=self.flash, **board)
        self.nonce = 100
        self.hello(host_kind)

    # ── images ─────────────────────────────────────────────────────────────
    def image(self, build, *, key=None, **kw):
        """An unsigned image that carries this rig's keys (``key``: another update key)."""
        return F.make_image(build, update_key=F.raw_public(key or self.key), authority_key=F.raw_public(self.authority), **kw)

    def signed(self, build, **kw):
        return F.sign(self.image(build, **kw), self.key)

    # ── one command, one answer ────────────────────────────────────────────
    def hello(self, host_kind=1):
        self.nonce += 1
        self.kind = host_kind
        return self.h.hello(host_kind=host_kind, nonce=self.nonce)

    def ask(self, name, cycles=2, **fields):
        """(code name, detail) of the command's ACK; None when none came."""
        cmd_id = self.h.send(name, fields)
        if self.h.ack(cmd_id) is None:
            self.sb.run_cycles(cycles)
        got = self.h.ack(cmd_id)
        return None if got is None else (NAME_OF_CODE[got["result"]], got["detail"])

    def begin(self, data, build, **changed):
        fields = {"size": len(data), "sha256": hashlib.sha256(data).digest(), "build_number": build, **changed}
        return self.ask("DFU_BEGIN", **fields)

    def chunk(self, data, k):
        return self.ask("DFU_DATA", offset=k * CHUNK, data=data[k * CHUNK:(k + 1) * CHUNK])

    def send_image(self, data, first=0):
        """Every chunk from ``first`` on; the first answer that is not ``ok``, else ``("ok", 0)``."""
        for k in range(first, -(-len(data) // CHUNK)):
            got = self.chunk(data, k)
            if got != ("ok", 0):
                return got
        return ("ok", 0)

    def install(self, data, build):
        """BEGIN, every chunk, END: the first answer that is not ``ok``."""
        for step in (lambda: self.begin(data, build), lambda: self.send_image(data), lambda: self.ask("DFU_END")):
            got = step()
            if got != ("ok", 0):
                return got
        return got

    def restart(self, reason=None):
        """REBOOT (or a reset for ``reason``, an esp_reset_reason_t), then a new session: its HELLO_ACK."""
        if reason is None:
            got = self.ask("REBOOT")
            if got != ("ok", 0):
                raise AssertionError(f"REBOOT was answered {got}")
        else:
            self.sb.reset(reason)
        return self.hello(self.kind)

    def confirm(self, build, cycles=101):
        self.sb.run_cycles(cycles)
        return self.ask("DFU_CONFIRM", build_number=build)

    def update(self, build, **kw):
        """A whole good update, confirmed."""
        for got in (self.install(self.signed(build, **kw), build), self.restart() and ("ok", 0), self.confirm(build)):
            if got != ("ok", 0):
                raise AssertionError(f"the update to b{build} ended {got}")

    # ── what is there ──────────────────────────────────────────────────────
    @property
    def running(self):
        return F.identity(self.flash.image)[1]

    def silent_for(self, seconds):
        self.sb.advance(int(seconds * 1e6))


class LinkUpdateRig(TeleopRig):
    """``TeleopRig`` whose board, limp, runs build ``build`` and takes updates; an erase takes ``erase_ms``."""

    def __init__(self, *, build=1, erase_ms=0, energise=False, image=None, rediscover=None, **board):
        self.key, self.authority = F.new_key(), F.new_key()
        self.flash = F.SoftFlash(self.image(build) if image is None else image)
        super().__init__(energise=energise, rediscover=rediscover, sb_kw={"flash": self.flash, "flash_erase_ms": erase_ms, **board})
        self.progress = []

    def image(self, build, **kw):
        return F.make_image(build, update_key=F.raw_public(self.key), authority_key=F.raw_public(self.authority), **kw)

    def signed(self, build, **kw):
        return F.sign(self.image(build, **kw), self.key)

    def update(self, data, build):
        """The engine's ``firmware_update``."""
        self.progress.clear()
        return self.engine.firmware_update(data, hashlib.sha256(data).digest(), build, lambda *at: self.progress.append(at))

    @property
    def running(self):
        return F.identity(self.flash.image)[1]

    def sent(self, *names):
        """The names of the update frames the board received, in order."""
        return [n for _t, n, _f, _s in self.sb.host_frames if n in names]
