# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's half of the board's signed update (spec B, B10; appendix protocol §3.6; ``native/firmware/core/dfu.h``).

``Updater`` takes one board through one update: ``begin``, ``data`` for every piece in order, ``end``, ``finish``. The
image comes in pieces because the engine sends it through the pipe; ``install`` is all four for a caller that holds it
whole (the bench). Everything runs on the caller's thread, over a ``BoardClient`` that already has a session.

**One chunk at a time.** The board erases a sector with both cores stopped, up to 400 ms, and its UART holds 128 bytes
meanwhile: whatever is sent before the ACK is lost. ``dfu_offset`` names the chunk the board waits for (a chunk or an ACK
was lost); the transfer goes on there. A new session ends the update on the board: nothing resumes across one, the caller
begins again.

**An image nobody has decided on.** The board takes no update while its image is on trial or another one waits for the
restart (``dfu_unconfirmed``). ``begin`` settles that: it confirms the image on trial if the board lets it, else it
restarts the board, which starts the waiting image or brings the old one back.

**When the new image is good.** ``finish`` restarts the board, connects anew, and confirms (DFU_CONFIRM) once the new
build answers with this build's protocol and a STATE has come in which it reads its whole arm (``reads_its_arm``). The board
refuses the confirm until its bus task has run 100 cycles (``dfu_state``), and while its servos answer worse than when the
update began (``dfu_unconfirmed``): both are asked again until ``CONFIRM_S`` is over, for a plug may be put back and a lost
reply comes again. Only then is the board restarted, unconfirmed, and the old image is back (``fw_arm_silent``). An image that
does not answer at all gets the EN pulse that ends its trial (``fw_silent``). Neither says anything against the image to the
board: it can be installed again. ``Confirmer`` confirms a board that comes on trial at any later connect (the PC was off,
the arm link died).

**Time.** ``fw_update_timeout_s(size)`` bounds a whole update: twice the worst case by the flash's datasheet, which grows
with the image. ``Updater`` holds itself to it, and each step to ``STEP_S``; the engine waits a little longer for a step
(``STEP_TIMEOUT_S``) and should rather watch the progress.
"""

from __future__ import annotations

import logging
from typing import Callable, NamedTuple, Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import codes as _codes

from . import clock as _clock

log = logging.getLogger("edubotics_armlink.dfu")

CHUNK = 512                     # every DFU_DATA but the last
SECTOR = 4096
UPDATE_ONLY_CODES = ("firmware_too_old", "schema_mismatch", "arm_spec_missing")  # the app's image is the cure
# The flash chip's worst (W25Q32JV: sector erase 400 ms, page program 3 ms) and the way there and back: 520 bytes at
# 2 Mbaud, the board's 5 ms look at its queue, and a USB driver that answers every 16 ms, twice.
ERASE_S = 0.4
CHUNK_S = 0.003 + 2 * 0.003 + 0.005 + 2 * 0.016
FIXED_S = 20.0                  # BEGIN, the check of the image and its signature, the restart, the confirm
RESTART_S = 15.0                # REBOOT to a new session: 1 s; with damaged NVS to erase 3.5 s (6 sectors)
CONFIRM_S = 10.0                # 100 cycles are 1 s
CONFIRM_RETRY_S = 0.2
CONFIRMER_RETRY_S = 2.0
STEP_S = 50.0                   # finish is the longest: a restart, a pulse and another start, the confirm, the way back
STEP_TIMEOUT_S = STEP_S + 15.0  # the last command of a step may have begun just before: DFU_END's two tries
REBOOTS = 3

_NS_PER_S = 1_000_000_000
_MISSING = _codes.BY_NAME["missing"].value      # what the board says of an arm that does not answer whole


class Result(NamedTuple):
    code: str
    detail: int = 0

    @property
    def ok(self) -> bool:
        return self.code == "ok"


OK = Result("ok")


def fw_update_timeout_s(size: int) -> float:
    """How long a whole update of ``size`` bytes may take: twice its worst case."""
    sectors, chunks = -(-size // SECTOR), -(-size // CHUNK)
    return 2.0 * (sectors * ERASE_S + chunks * CHUNK_S + FIXED_S)


def reads_its_arm(state) -> bool:
    """A STATE of an image that finds its arm well and reads every servo of it; or finds it unwell, which the board judges.
    An image whose probe is good and whose cycle reads nothing would confirm itself otherwise."""
    fields = state.fields
    return not fields["missed_mask"] or not fields["flags"] >> G.STATE_FLAGS_BIT_PROBE_OK & 1


class Updater:
    """One update of the board behind ``client``, which has a session, of the usual kind or update-only.
    ``last_state()``: the newest STATE as the client received it (None: none yet). ``between()`` is called before every command, while the
    board listens: what others have for it goes out there. After ``finish`` the client has a session of the usual kind, or
    the result says why not."""

    def __init__(self, client, *, last_state: Callable[[], object], between: Callable[[], None] = lambda: None,
                 clock=_clock.SYSTEM):
        self._client = client
        self._last_state = last_state
        self._between = between
        self._clock = clock
        self.size = self.build = 0
        self.at = 0                             # the byte the board waits for
        self._end_ns = self._until_ns = None    # of the whole update, and of the step under way

    # ── the four steps ─────────────────────────────────────────────────────
    def begin(self, size: int, sha256: bytes, build_number: int) -> Result:
        """``ok`` with ``detail`` 1: this build runs and is confirmed already, nothing is left to do."""
        self.size, self.build, self.at = size, build_number, 0
        self._end_ns = self._clock.monotonic_ns() + int(fw_update_timeout_s(size) * _NS_PER_S)
        self._step()
        tried = set()
        while True:
            if self._client.session is None:                    # the link broke the transfer before this one
                got = self._connect()
                if not got.ok:
                    return got
            if self._runs_confirmed(build_number):
                return Result("ok", 1)
            got = self._ask("DFU_BEGIN", size=size, sha256=sha256, build_number=build_number)
            if got.code in tried:
                return got
            tried.add(got.code)
            if got.code == "dfu_unconfirmed":
                got = self._settle()
            elif got.code == "dfu_state" and self._in_update():
                got = self._connect()           # a transfer somebody left: a new session ends it
            else:
                return got
            if not got.ok:
                return got

    def data(self, offset: int, piece: bytes) -> Result:
        """The bytes from ``offset`` on, chunk by chunk; pieces come in order and end on a chunk's border."""
        self._step()
        if offset % CHUNK or offset + len(piece) > self.size or (len(piece) % CHUNK and offset + len(piece) != self.size):
            return Result("bad_length")
        end, moved_back = offset + len(piece), 0
        while self.at < end:
            if self._late():
                log.warning("the update has taken longer than %d bytes may: given up", self.size)
                self._connect()                 # a new session ends it on the board too
                return Result("dfu_aborted")
            if self.at < offset:                # the board stands before this piece: it forgot, nothing can be sent for it
                return Result("dfu_offset", self.at // CHUNK)
            at = self.at
            got = self._ask("DFU_DATA", offset=at, data=piece[at - offset:at - offset + CHUNK])
            if got.ok:
                self.at = min(at + CHUNK, end)
            elif got.code == "dfu_offset" and got.detail * CHUNK != at and moved_back < 3:
                self.at = got.detail * CHUNK    # ahead: only the ACK was lost; behind: the chunk was
                moved_back += self.at < at
            else:
                return got
        return OK

    def end(self) -> Result:
        """The board checks the whole image and its signature, and selects it for the next start."""
        self._step()
        return self._ask("DFU_END")

    def finish(self) -> Result:
        """The restart, and the new image's confirm. ``dfu_aborted``, ``fw_silent`` and ``fw_arm_silent``: the old image runs."""
        self._step()
        got = self.restart()
        if got.code == "no_board" and not self._client.failed:
            log.warning("build %d answers nothing; the EN pulse ends its trial", self.build)
            self._client.pulse()                # to the chip a power-on: nothing is held against the image
            got = Result("fw_silent") if self._old_image_is_back(self._connect()) else got
        if not got.ok:                          # (the old firmware may be one this app cannot speak to)
            return Result("dfu_aborted") if got.code in UPDATE_ONLY_CODES else got
        ack = self._ack()
        if ack["build_number"] != self.build:
            log.warning("build %d runs after the restart, not %d", ack["build_number"], self.build)
            return Result("dfu_aborted")
        got = self.confirm()
        if not got.ok:                          # it stays unconfirmed: the next start is the old image's
            back = self.restart()
            log.warning("build %d was not confirmed (%s %d); restarted: %s", self.build, got.code, got.detail, back.code)
            if self._old_image_is_back(back):
                return Result("fw_arm_silent", got.detail) if got.code == "dfu_unconfirmed" else Result("dfu_aborted")
        return got

    # ── what they are made of ──────────────────────────────────────────────
    def restart(self) -> Result:
        """REBOOT and a new session of the usual kind."""
        before = self._ack()
        got = Result("busy")
        for _ in range(REBOOTS):
            if self._late():
                break
            got = self._ask("REBOOT")
            if got.ok or got.code != "busy":    # busy: the answer was lost with the session, or the board is not idle
                break
            now = self._connect()
            if now.ok and before is not None and self._ack()["boot_id"] != before["boot_id"]:
                return OK                       # it had restarted all the same
        if not got.ok:
            return got
        return self._connect(before)

    def confirm(self) -> Result:
        """The image on trial, confirmed as soon as the board lets us, and asked for as long as it may still do so."""
        began = self._clock.monotonic_ns()
        deadline = self._within(CONFIRM_S)
        while True:
            ack, seen = self._ack(), self._last_state()
            if ack is None:
                got = Result("busy")
            elif ack["ota_state"] != G.OTA_STATE_PENDING_VERIFY:
                return OK
            elif seen is None or seen.arrival_mono_ns < began or not reads_its_arm(seen):
                got = Result("dfu_unconfirmed", _MISSING)
            else:
                got = self._ask("DFU_CONFIRM", build_number=ack["build_number"])
                if got.code not in ("dfu_state", "busy", "dfu_unconfirmed"):
                    if got.ok:
                        settle_ack(self._client)
                    return got
            if self._client.failed:
                return Result("no_board")       # the cable is out: nobody answers any more
            if self._clock.monotonic_ns() >= deadline:
                return got
            self._pause(CONFIRM_RETRY_S)

    def _settle(self) -> Result:
        session = self._client.session
        update_only = session is not None and session.update_only
        if not update_only and self._on_trial() and self.confirm().ok:
            return OK
        got = self.restart()
        if got.code in UPDATE_ONLY_CODES:       # this app cannot judge that image: whichever starts now is replaced
            again = self._client.connect(update_only=True)
            got = OK if again.code == "ok" else Result(again.code)
        elif got.ok and self._on_trial():
            return self.confirm()               # the image that waited for this restart
        return got

    def _in_update(self) -> bool:
        state = self._last_state()
        return state is not None and state.fields["kernel_state"] == G.KERNEL_STATE_UPDATE

    def _on_trial(self) -> bool:
        ack = self._ack()
        return ack is not None and ack["ota_state"] == G.OTA_STATE_PENDING_VERIFY

    def _connect(self, before=None) -> Result:
        """A new session of the usual kind; with ``before`` (a HELLO_ACK) one of a later start than that."""
        deadline = self._within(RESTART_S)
        while True:
            got = self._client.connect()
            if got.code == "ok" and (before is None or got.hello_ack["boot_id"] != before["boot_id"]):
                return OK
            if got.code not in ("ok", "no_board") or self._client.failed or self._clock.monotonic_ns() >= deadline:
                return Result(got.code if got.code != "ok" else "dfu_aborted")
            self._pause(CONFIRM_RETRY_S)

    def _old_image_is_back(self, got: Result) -> bool:
        """After a restart that ended the new image's trial: ``got`` is what the connect said."""
        return got.code in UPDATE_ONLY_CODES or got.ok and self._ack()["build_number"] != self.build

    # ── time ───────────────────────────────────────────────────────────────
    def _step(self) -> None:
        self._until_ns = self._clock.monotonic_ns() + int(STEP_S * _NS_PER_S)
        if self._end_ns is not None:
            self._until_ns = min(self._until_ns, self._end_ns)

    def _within(self, seconds: float) -> int:
        deadline = self._clock.monotonic_ns() + int(seconds * _NS_PER_S)
        return deadline if self._until_ns is None else min(deadline, self._until_ns)

    def _late(self) -> bool:
        return self._until_ns is not None and self._clock.monotonic_ns() >= self._until_ns

    def _pause(self, seconds: float) -> None:
        """The client's world goes on meanwhile: its reader thread, or the pumping of a client without one."""
        self._client._wait_for(lambda: False, self._clock.monotonic_ns() + int(seconds * _NS_PER_S))

    def _ack(self):
        session = self._client.session
        return None if session is None else session.hello_ack

    def _runs_confirmed(self, build) -> bool:
        ack = self._ack()
        return (ack is not None and ack["build_number"] == build and ack["variant"] == G.VARIANT_PROD
                and ack["ota_state"] != G.OTA_STATE_PENDING_VERIFY)

    def _ask(self, name, **fields) -> Result:
        self._between()
        got = self._client.command(name, fields)
        return Result(got.code, got.detail)


def settle_ack(client) -> None:
    """The running session's HELLO_ACK told that the image was on trial; it no longer is."""
    session = client.session
    if session is not None:
        session.hello_ack["ota_state"] = G.OTA_STATE_VALID


class Confirmer:
    """Confirms an image that is on trial at any connect, without an update of ours under way (``ArmLink.supervise``)."""

    def __init__(self, clock=_clock.SYSTEM):
        self._clock = clock
        self._session, self._since_ns = None, 0
        self._pending = None
        self._next_ns = 0
        self._told = None

    def step(self, client, last_state) -> None:
        """One look; never waits."""
        pending, now = self._pending, self._clock.monotonic_ns()
        session = client.session
        if session is not self._session:
            self._session, self._since_ns = session, now
        if pending is not None:
            if not pending.done:
                return
            self._pending = None
            if pending.result.ok:
                settle_ack(client)
                log.info("build %d confirmed", pending.fields["build_number"])
            elif self._told != (pending.result.code, pending.result.detail):
                self._told = (pending.result.code, pending.result.detail)
                log.warning("build %d is not confirmed: %s %d", pending.fields["build_number"], *self._told)
            return
        if (session is None or session.update_only or session.hello_ack["ota_state"] != G.OTA_STATE_PENDING_VERIFY
                or last_state is None or last_state.arrival_mono_ns < self._since_ns or not reads_its_arm(last_state)
                or now < self._next_ns):
            return
        self._next_ns = now + int(CONFIRMER_RETRY_S * _NS_PER_S)
        self._pending = client.submit("DFU_CONFIRM", {"build_number": session.hello_ack["build_number"]})


def install(updater: Updater, image: bytes, sha256: bytes, build_number: int,
            progress: Optional[Callable[[int, int], None]] = None) -> Result:
    """All four steps with the whole image at hand; ``progress(bytes the board has, all)`` after every sector."""
    got = updater.begin(len(image), sha256, build_number)
    if not got.ok or got.detail:
        return got
    for at in range(0, len(image), SECTOR):
        got = updater.data(at, image[at:at + SECTOR])
        if not got.ok:
            return got
        if progress is not None:
            progress(min(at + SECTOR, len(image)), len(image))
    got = updater.end()
    return updater.finish() if got.ok else got
