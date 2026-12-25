# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The signed update of the image just built, under QEMU: ESP-IDF's own bootloader, partition table and rollback, a real
flash file, the wire (spec B, B10; P7 before the bench).

``fwbuild.py --qemu-board`` runs this in the container; ``--update-cuts <n>`` says how many power cuts (``build.sh``). The
image is the one built, with throwaway keys made in this process instead of its scratch keys (``fwimage``), so it can be
signed here; every instruction in it is the shipped one.

``takes`` and ``refuses`` are one board's life: it takes an update, starts it on trial, confirms it, takes the next one
WITH the new image, lets that one roll back, takes it again, and refuses whatever is not ours. ``wears`` is a flash that goes
bad in a confirmed board: no spot of it may lead to a board that takes no update any more, or starts what failed. ``gate`` is the
provisioning passthrough with the chip's own signature check. ``stack`` runs the image with ``qemu_hooks.c`` in it
through both signature checks and asks how much stack is left. A failed scenario or cut is begun again as
``qemu_board.py``'s are.

**The power cuts.** QEMU's ``blklogwrites`` writes down every write to the flash of such a life. A cut is then a flash as
it stood after the first k writes, with the next one done in part: an erase that got to some bits, a page program that
missed some (``torn``). The board is started on it, must answer, run a whole image that our key signed, and take a whole
update. So the cut falls exactly between an erase and the write behind it, where a killed process hardly ever does; the
writes that select, start, judge and confirm an image are cut one by one, those of the image itself at random.

What this cannot show: a software reset does not start here (``qemu_board.py``), so every restart is a power-on; a flash
cell that reads now 0 and now 1; the time a real flash takes. Those are the bench's (P7).
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import random
import struct
import time
import zlib

import fwimage
import qemu_board as qb

APP_AT, SLOT = 0x20000, 0x1E0000
OTADATA_AT, NVS_AT = 0x17000, 0x11000
SECTOR, CHUNK = 4096, 512
SLOT_1, SPARE_AT = APP_AT + SLOT, OTADATA_AT + SECTOR
STACK_LEFT = 2048           # of each task's 8 KB, after the longest way through it (B09's bar)
AT_ONCE = max(1, len(os.sched_getaffinity(0)) // 4) if hasattr(os, "sched_getaffinity") else 1   # boards at a time
DEAF_STATES = 50            # half of what a board sends in a second
OK = "ok"


class Images:
    """The built image under any number, with keys of this process."""

    def __init__(self, app: bytes, update_raw: bytes, authority_raw: bytes):
        self.key, self.authority, self.stranger = (fwimage.new_key() for _ in range(3))
        self._app = fwimage.changed(app, replace=((update_raw, fwimage.raw_public(self.key)),
                                                  (authority_raw, fwimage.raw_public(self.authority))))
        self.build = struct.unpack_from("<I", app, fwimage.DESC_AT + 4)[0]
        self.variant = app[fwimage.DESC_AT + 8]
        self._made = {}

    def image(self, build, **kw):
        return fwimage.changed(self._app, build=build, **kw)

    def signed(self, build):
        if build not in self._made:
            self._made[build] = fwimage.signed(self.image(build), self.key)
        return self._made[build]


def flash_of(merged: bytes, image: bytes) -> bytes:
    """The 4 MB a kit leaves the workshop with (``merged``: bootloader, tables and app as built), with another app."""
    return merged[:APP_AT] + image + merged[APP_AT + len(image):]


# ── what a run wrote ───────────────────────────────────────────────────────
def writes_of(path) -> list:
    """[(offset, bytes)] of a blklogwrites file, in order (dm-log-writes' format)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    magic, version, _entries, size = struct.unpack_from("<QQQI", raw, 0)
    if (magic, version) != (0x6A736677736872, 1):
        raise ValueError("not a log of writes")
    out, at = [], size
    while at + 32 <= len(raw):
        sector, sectors, flags, _data_len = struct.unpack_from("<QQQQ", raw, at)
        if not sectors and not flags:
            break
        at += size
        if sectors and not flags & 4:                            # 4: a discard, without data
            out.append((sector * size, raw[at:at + sectors * size]))
            at += sectors * size
    return out


def after(start: bytes, writes: list, k: int) -> bytearray:
    out = bytearray(start)
    for at, data in writes[:k]:
        out[at:at + len(data)] = data
    return out


def torn(old: bytes, new: bytes, rng) -> bytes:
    """A flash operation the power left in the middle: only 0 → 1 (an erase) or only 1 → 0 (a program), a random part of
    the bits, from none to all of them, differently in every page."""
    out = bytearray(old)
    for page in range(0, len(new), 256):
        part = rng.random() ** rng.choice((0.2, 1, 5))
        for k in range(page, min(page + 256, len(new))):
            change = old[k] ^ new[k]
            if change:
                out[k] = old[k] ^ sum(1 << bit for bit in range(8) if change >> bit & 1 and rng.random() < part)
    return bytes(out)


def name_of(at: int) -> str:
    """Which part of the flash an offset lies in."""
    if OTADATA_AT <= at < OTADATA_AT + 2 * SECTOR:
        return "selection"
    if NVS_AT <= at < OTADATA_AT:
        return "record"
    return "slot" if at >= APP_AT else "?"


# ── a board ────────────────────────────────────────────────────────────────
class Life:
    """One flash and the boards that run on it, one after the other."""

    def __init__(self, qemu, folder, flash: bytes):
        os.makedirs(folder, exist_ok=True)
        self.qemu, self.folder = qemu, folder
        self.path = os.path.join(folder, "flash.bin")
        with open(self.path, "wb") as fh:
            fh.write(flash)
        self.board = None
        self.runs = []                       # (the flash before, the writes) of every logged run
        self.excused, self.own_fault, self.restarts = False, False, []    # and what its boards did that nobody asked for
        self._nonce = 0x100
        self.asked, self.resent = 0, 0       # commands, and those whose answer did not come the first time
        self.unheard = []                    # what a DFU_BEGIN said that missed a servo, in words

    def flash(self) -> bytes:
        with open(self.path, "rb") as fh:
            return fh.read()

    def power_on(self, log=False):
        """A start of the chip; its HELLO_ACK (None: it does not answer)."""
        self._before = self.flash() if log else None
        self._log = os.path.join(self.folder, "log") if log else None
        self.board = qb.QemuBoard(self.qemu, None, self.folder, qb._arm(), self._log)
        self._nonce += 1
        ack = self.board.hello(self._nonce) if self.board.probe() else None
        self.board.beating = ack is not None
        return ack

    def begin_again(self):
        """This computer was late, and no board of this life failed by itself (``qemu_board.py``)."""
        return self.excused and not self.own_fault

    def power_off(self):
        """The power goes. Nothing is asked first."""
        self.board.reason_read()
        worst_s = self.board.computer_worst()
        too_often = qb.TALLY.add(self.board, worst_s)
        self.excused |= qb.held_up(self.board, worst_s)
        self.own_fault |= too_often or qb.own_fault(self.board, worst_s)
        restarted = qb.by_itself(self.board, worst_s, too_often)
        if restarted:
            self.restarts.append(restarted)
        self.board.close()
        self.board = None
        if self._log:
            self.runs.append((self._before, writes_of(self._log)))
            os.unlink(self._log)

    def restart(self, **kw):
        self.power_off()
        return self.power_on(**kw)

    # ── the update, by the wire ────────────────────────────────────────────
    def ask(self, name, timeout=None, **fields):
        """A command's answer; without one the same command again, as the arm link does. This QEMU's UART model needs it: it
        forgets the end of a burst when its receive timeout fires while the driver's interrupt is being acknowledged
        (hw/char/esp32_uart.c, UART_INT_CLR; measured: 1 frame in 2 500 without a flash write, 1 in 200 with one), until
        more bytes come. On the chip that timeout counts from the last byte, so it cannot fire there."""
        timeout = max(1.0, qb.G.ACK_RULES[name]["deadline_ms"] / 1000) if timeout is None else timeout
        self.asked += 1
        got = self.board.do(name, timeout, **fields)
        for _ in range(2):
            if got is not None:
                break
            self.resent += 1
            got = self.board.do(name, timeout, cmd_id=self.board._cmd_id, **fields)
        if got is None:
            self._silent(name)
        return got

    def _silent(self, name):
        """Three times no answer. A board whose STATE goes on is deaf, and that is its own fault, however late this computer
        was: its UART's model loses the end of one burst in 200, not of three in a row."""
        now = self.board.now()
        states = sum(at > now - 1.0 for at, what, _fields, _seq in list(self.board.frames) if what == "STATE")
        self.own_fault |= states >= DEAF_STATES
        self.restarts.append(f"{name} never answered, {states} STATEs in the last second")

    def begin(self, data, build, **changed):
        fields = {"size": len(data), "sha256": hashlib.sha256(data).digest(), "build_number": build, **changed}
        since = self.board.now()
        got = self.ask("DFU_BEGIN", **fields)
        missed = next((a["detail"] for a in reversed(self.board.named("ACK")) if a["cmd_id"] == self.board._cmd_id), 0) if got == "dfu_state" else 0
        if missed:
            late_ms = 1000 * self.board.computer_late(since, self.board.now())
            self.unheard.append(f"DFU_BEGIN heard nothing of servo(s) {', '.join(str(n + 1) for n in range(16) if missed >> n & 1)}, this computer late by "
                                f"{late_ms:.0f} ms meanwhile")
        return got

    def send(self, data):
        """Every chunk; the first answer that is not ``ok``, else ``ok``."""
        for at in range(0, len(data), CHUNK):
            got = self.ask("DFU_DATA", offset=at, data=data[at:at + CHUNK])
            if got != OK:
                return f"{got} at {at}"
        return OK

    def install(self, data, build):
        """BEGIN, the image, END: the first answer that is not ``ok``."""
        got = self.begin(data, build)
        if got == OK:
            got = self.send(data)
        if got == OK:
            started = time.monotonic()
            got = self.ask("DFU_END", timeout=10.0)
            self.end_s = time.monotonic() - started
        return got

    def confirm(self, build):
        end = time.monotonic() + 5.0
        while time.monotonic() < end:
            got = self.ask("DFU_CONFIRM", build_number=build)
            if got != "dfu_state":           # the self-test's 100 cycles
                return got
            time.sleep(0.1)
        return got


def refusal(life, data, build):
    """The answer that keeps an image off: DFU_BEGIN's, or, where the description decides (bench), the first chunk's."""
    got = life.begin(data, build)
    return got if got != OK else life.send(data[:CHUNK]).split(" at ")[0]


def running(ack):
    return None if ack is None else (ack["build_number"], ack["ota_state"])


def slot_images(flash: bytes, images: Images) -> dict:
    """{slot: (build, ours)} of the slots that hold a whole image. The workshop's, flashed over USB, has no signature."""
    out = {}
    for slot in (0, 1):
        data = flash[APP_AT + slot * SLOT:APP_AT + (slot + 1) * SLOT]
        size = fwimage.whole(data)
        if size:
            build = struct.unpack_from("<I", data, fwimage.DESC_AT + 4)[0]
            want = images.image(build) if build == images.build else images.signed(build)
            out[slot] = (build, bytes(data[:len(want)]) == want)
    return out


# ── the scenarios ──────────────────────────────────────────────────────────
VALID, PENDING, ROLLED_BACK = 0, 1, 2


def takes(life, images, p):
    """A's update to B, B's trial and confirm, B's own update to C, C's rollback, and C again; every write is logged."""
    a, b, c, d = (images.build + k for k in range(4))
    p.equal(running(life.power_on(log=True)), (a, VALID), "the image the kit came with")
    p.equal(life.install(images.signed(b), b), OK, "the update")
    p.equal(life.begin(images.signed(c), c), "dfu_unconfirmed", "another update before the restart")
    life.told = {"end_s": round(life.end_s, 3)}
    p.equal(running(life.restart(log=True)), (b, PENDING), "the new image's first start")
    p.equal(life.begin(images.signed(c), c), "dfu_unconfirmed", "an update under a trial")
    p.equal(life.confirm(b), OK, "DFU_CONFIRM")
    p.equal(running(life.restart(log=True)), (b, VALID), "after the confirm")
    p.equal(refusal(life, images.signed(a), a), "downgrade", "back to the old image")
    p.equal(life.install(images.signed(c), c), OK, "the update by the updated image")
    p.equal(running(life.restart(log=True)), (c, PENDING), "the third image's first start")
    p.equal(running(life.restart(log=True)), (b, ROLLED_BACK), "nobody confirmed it")
    p.equal(life.install(images.signed(c), c), OK, "a power cut bans nothing")
    p.equal(running(life.restart()), (c, PENDING), "its second first start")
    p.equal(life.confirm(c), OK, "and its confirm")
    p.equal(life.install(images.signed(d), d), OK, "into the first slot again")
    p.equal(running(life.restart()), (d, PENDING), "the fourth")


def named(flash):
    """What the two selection entries say: (slot, state), or None for one the bootloader cannot read."""
    out = []
    for at in (OTADATA_AT, SPARE_AT):
        number, state, checksum = struct.unpack_from("<I20xII", flash, at)
        readable = number != 0xFFFFFFFF and checksum == zlib.crc32(number.to_bytes(4, "little"), 0xFFFFFFFF)
        out.append(((number - 1) % 2, state) if readable else None)
    return out


def spoil(life, at, size):
    """The flash itself: these bytes have gone bad while the board was off."""
    flash = bytearray(life.flash())
    flash[at:at + size] = bytes(size)
    with open(life.path, "wb") as fh:
        fh.write(flash)


def wears(life, images, p):
    """The confirmed image goes bad in its slot; and, another year, the entry that names it, with a failed image beside it."""
    a, b, c, d, e = (images.build + k for k in range(5))
    p.equal(running(life.power_on()), (a, VALID), "the image the kit came with")
    p.equal(life.install(images.signed(b), b), OK, "the update")
    p.equal(running(life.restart()), (b, PENDING), "its first start")
    p.equal(life.confirm(b), OK, "its confirm")
    life.power_off()
    selection = named(life.flash())
    spoil(life, SLOT_1 + 0x20000, 64)
    p.equal(running(life.power_on()), (a, VALID), "the old one runs: the confirmed one has a bad spot")
    p.equal(running(life.restart()), (a, VALID), "and at the next start")
    p.equal(named(life.flash()), selection, "a start writes no selection")
    p.equal(life.install(images.signed(c), c), OK, "an update, at once")
    p.equal(running(life.restart()), (c, PENDING), "it runs")
    p.equal(life.confirm(c), OK, "and is confirmed")
    p.equal(life.install(images.signed(d), d), OK, "the next one")
    p.equal(running(life.restart()), (d, PENDING), "on trial")
    p.equal(running(life.restart()), (c, ROLLED_BACK), "nobody confirmed it")
    life.power_off()
    p.equal(named(life.flash()), [(1, 2), (1, 2)], "the start that found it failed: both entries name the running image")
    spoil(life, SPARE_AT, 32)
    p.equal(running(life.power_on()), (c, VALID), "with one of them gone the image that failed does not come back")
    life.power_off()
    spoil(life, SLOT_1 + 0x20000, 64)
    p.equal((running(life.power_on()) or (None,))[0], d, "and when the running one goes bad it is there: nobody had anything against it")
    p.equal(life.install(images.signed(e), e), OK, "and an update goes on")
    p.equal(running(life.restart()), (e, PENDING), "and runs")


def half_selected():
    """``esp_ota_select_entry_t`` that selects slot 1 (sequence number 2, a new image), one bit of its checksum still unwritten."""
    number = (2).to_bytes(4, "little")
    checksum = zlib.crc32(number, 0xFFFFFFFF)               # 0x55F63774: its highest bit is to become 0
    return number + b"\xff" * 20 + bytes(4) + (checksum | 1 << 31).to_bytes(4, "little")


def refuses(life, images, p):
    """What is not ours, by the chip's own check of the whole image; and the slot it was written to is never started."""
    a = images.build
    b = a + 1
    good = images.signed(b)
    image = good[:-68]
    flipped = bytearray(good)
    flipped[len(image) // 2] ^= 1
    # Erased flash reads 0xFF, so a signature that ends in it (one in 256) is whole without its last byte: that one is not „cut short".
    cases = {
        "unsigned": image, "unsigned, zeros for a signature": image + bytes(68),
        "a stranger's key": fwimage.signed(image, images.stranger), "one byte of the image": bytes(flipped),
        "one byte of the signature": good[:-1] + bytes([good[-1] ^ 1]), "the block's version": image + b"\1" + good[len(image) + 1:],
        "another build's signature": image + images.signed(b + 1)[-68:], "cut short": good.rstrip(b"\xff")[:-1], "half of it": good[:len(good) // 2],
    }
    p.equal(running(life.power_on()), (a, VALID), "the image the kit came with")
    for name, data in cases.items():
        p.equal(life.install(data, b), "dfu_signature", name)
        p.equal(life.board.restarted_by_itself(), 0, f"{name}: the chip restarted by itself")
    life.power_off()
    flash = bytearray(life.flash())
    p.expect(set(flash[SLOT_1:SLOT_1 + SECTOR]) == {0xFF}, "what was refused is still in the slot")
    # A cut inside a good update's selection: an entry for the other slot, one bit of it not yet what it will be. Whatever it
    # reads later, it must be gone before anything is written into the slot it would start.
    flash[SPARE_AT:SPARE_AT + SECTOR] = half_selected().ljust(SECTOR, b"\xff")
    with open(life.path, "wb") as fh:
        fh.write(flash)
    p.equal(running(life.power_on()), (a, VALID), "after every refusal, beside a selection that does not read")
    p.equal(life.begin(image, b), OK, "an unsigned image")
    p.equal(life.send(image), OK, "written whole, and never ended")
    life.power_off()
    p.equal(named(life.flash()), [(0, 2), (0, 2)], "both entries name the running image, confirmed")
    p.equal(running(life.power_on()), (a, VALID), "a whole unsigned image in the other slot")
    for name, data, want in (("the sender's number is a lie", images.signed(b + 1), "dfu_image at 0"),
                             ("another board's", fwimage.signed(images.image(b, board=2), images.key), "dfu_image at 0")):
        p.equal(life.begin(data, b), OK, name)
        p.equal(life.send(data), want, name)
    p.equal(life.install(good, b), OK, "and ours")
    p.equal(running(life.restart()), (b, PENDING), "ours, started")


def challenge_message(told):
    return bytes(told["nonce"]) + bytes(told["mac"]) + told["counter"].to_bytes(4, "little") + b"EDUBOTICS-PROVISION-V1"


def gate(life, images, p):
    """PROV_CHALLENGE and PROV_UNLOCK against the chip's own signature check; one READ and one refused WRITE."""
    ack = life.power_on()
    board = life.board
    if not p.expect(ack is not None, "no HELLO_ACK"):
        return
    time.sleep(2.0)                                                  # the gate is closed for 2 s after a start

    def challenge():
        mark = len(board.frames)
        got = life.ask("PROV_CHALLENGE")
        told = board.named("PROV_CHALLENGE_ACK", mark)
        return got, told[-1] if told else None

    got, first = challenge()
    p.equal(got, OK, "PROV_CHALLENGE")
    if first is None:
        return
    p.equal(first["mac"], ack["mac"], "the challenge's MAC")
    p.equal(life.ask("PROV_UNLOCK", sig=fwimage.sign_raw(images.stranger, challenge_message(first))), "bad_signature", "a stranger")
    p.equal(life.ask("PROV_CHALLENGE"), "busy", "the lock-out")
    time.sleep(2.1)
    got, second = challenge()
    p.equal(got, OK, "the next PROV_CHALLENGE")
    p.expect(second and second["nonce"] != first["nonce"] and second["counter"] == first["counter"] + 1, "a new nonce")
    p.equal(life.ask("PROV_UNLOCK", sig=fwimage.sign_raw(images.authority, challenge_message(second))), OK, "the authority")
    mark = len(board.frames)
    p.equal(life.ask("PASSTHROUGH", timeout_ms=500, expected_replies=1, pkt=bytes.fromhex("ffff01040203029f"[:12]) +
                     bytes([2, ~(1 + 4 + 2 + 3 + 2) & 0xFF])), OK, "a READ through the board")
    reply = board.named("PASSTHROUGH_REPLY", mark)
    p.expect(reply and reply[0]["n_replies"] == 1 and bytes(reply[0]["bytes"])[5:7] == b"\x09\x03", f"the servo's model: {reply}")
    writes = len(board.writes)
    p.equal(life.ask("PASSTHROUGH", timeout_ms=20, expected_replies=1, pkt=bytes([255, 255, 1, 4, 3, 5, 2, ~(1 + 4 + 3 + 5 + 2) & 0xFF])),
            "passthrough_forbidden", "a WRITE of the id")
    p.equal(board.writes[writes:], [], "writes on the servo bus")
    counter = second["counter"]
    life.restart()
    board = life.board
    time.sleep(2.0)
    got, third = challenge()
    p.expect(third and third["counter"] == counter + 1, "the counter goes on after a power cut")


def stack(life, images, p):
    """Both checks of a signature run on the link task's stack."""
    p.expect(life.power_on() is not None, "no HELLO_ACK")
    b = images.build + 1
    p.equal(life.install(images.signed(b), b), OK, "the update")
    life.restart()
    time.sleep(2.0)
    mark = len(life.board.frames)
    p.equal(life.ask("PROV_CHALLENGE"), "dfu_unconfirmed", "no provisioning under a trial")
    p.equal(life.confirm(b), OK, "DFU_CONFIRM")
    p.equal(life.ask("PROV_CHALLENGE"), OK, "PROV_CHALLENGE")
    told = life.board.named("PROV_CHALLENGE_ACK", mark)
    if p.expect(told, "no challenge"):
        p.equal(life.ask("PROV_UNLOCK", sig=fwimage.sign_raw(images.authority, challenge_message(told[-1]))), OK, "PROV_UNLOCK")
    answer = life.board.hook("s")
    if p.expect(answer, "no stack reading"):
        left = {"bus": int(answer[1]), "link": int(answer[2])}
        life.told = {"stack_free": left}
        p.expect(min(left.values()) >= STACK_LEFT, f"stack never used: {left}, at least {STACK_LEFT} wanted")


SCENARIOS = {"takes": takes, "refuses": refuses, "wears": wears, "gate": gate}
HOOKED = {"stack": stack}


# ── the power cuts ─────────────────────────────────────────────────────────
def cuts_of(runs: list, count: int, seed: int) -> list:
    """[(run, k, torn)]: every write of the selection and the record, clean and torn, as far as ``count`` goes (a sample
    of them when it does not); the rest at random writes of the image."""
    rng = random.Random(seed)
    key = [(r, k, tear) for r, (_start, writes) in enumerate(runs) for k, (at, _data) in enumerate(writes)
           if name_of(at) != "slot" for tear in (False, True)]
    slot = [(r, k) for r, (_start, writes) in enumerate(runs) for k, (at, _data) in enumerate(writes) if name_of(at) == "slot"]
    rng.shuffle(key)
    chosen = key[:count * 3 // 4] if len(key) > count * 3 // 4 else key
    return chosen + [(*rng.choice(slot), rng.random() < 0.7) for _ in range(count - len(chosen))]


def one_cut(args):
    """(what was cut, what ran then, problems, how often it was begun again, what is to be said of it all the same) of one cut."""
    qemu, folder, images, runs, (run, k, tear), seed, newest = args
    start, writes = runs[run]
    flash = after(start, writes, k)
    at, data = writes[k]
    what = f"{name_of(at)} in run {run}, write {k} of {len(writes)}{', torn' if tear else ''}"
    if tear:
        flash[at:at + len(data)] = torn(bytes(flash[at:at + len(data)]), data, random.Random(f"{seed}/{run}/{k}"))

    def lives_on(life, p):
        ack = life.power_on()
        if not p.expect(ack is not None, "the board does not answer"):
            return None
        build, state = running(ack)
        p.expect(build in {images.build + n for n in range(4)}, f"build {build} runs")
        whole = slot_images(life.flash(), images)
        p.expect((build, True) in whole.values(), f"build {build} runs, and the slots hold {whole}")
        if state == PENDING:
            p.equal(life.confirm(build), OK, f"the confirm of build {build}")
        p.equal(life.install(images.signed(newest), newest), OK, "a whole update after the cut")
        p.equal(running(life.restart()), (newest, PENDING), "the update after the cut, started")
        return build, state
    got, p, again, life = lived(qemu, folder, bytes(flash), lives_on)
    return what, got, p, again, [] if p else notes_of(life)


def lost_at_most(asked):
    """Answers this QEMU's UART may cost (``Life.ask``): with three to spare, one in a hundred."""
    return 3 + asked // 100


def notes_of(life):
    """In words, also when all went well: what its boards did that nobody asked for."""
    out = [f"by itself: {text}" for text in life.restarts] + life.unheard
    if life.resent:
        out.append(f"{life.resent} of {life.asked} commands were sent again, for their answer had not come")
    return out


def lived(qemu, folder, flash, scenario):
    """(what ``scenario(life, problems)`` returned, problems, how often it was begun again, the life)."""
    for again in range(qb.REPEATS + 1):
        p, life, got = qb.Problems(), Life(qemu, folder, flash), None
        try:
            got = scenario(life, p)
        except Exception as exc:  # noqa: BLE001 - a scenario that breaks is a failed one, with its reason
            p.append(f"{type(exc).__name__}: {exc}")
        finally:
            if life.board is not None:
                life.power_off()
        if not p and life.own_fault:
            p.append("nothing else went wrong, but")
        if not p and life.resent > lost_at_most(life.asked):
            p.append("too many answers were lost")
        if p:
            p.extend(notes_of(life))
        if not p or not life.begin_again():
            break
        if again < qb.REPEATS:
            print(f"qemu-update {os.path.basename(folder)}: again ({'; '.join(p)})", flush=True)
    return got, p, again, life


def power_cuts(qemu, work, images, runs, count, seed):
    """({cut: problems}, {what ran afterwards: how often}, how many were begun again)."""
    newest = images.build + 9
    images.signed(newest)
    jobs = [(qemu, os.path.join(work, f"cut{n}"), images, runs, cut, seed, newest) for n, cut in enumerate(cuts_of(runs, count, seed))]
    failed, ran, repeated = {}, {}, 0
    # threads: each board's QEMU and servos are processes of their own
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        for what, got, problems, again, notes in pool.map(one_cut, jobs):
            repeated += again > 0
            for text in notes:
                print(f"qemu-update cut: {what}: went well; {text}", flush=True)
            label = f"{what.split(' in ')[0]}{', torn' if 'torn' in what else ''} → " + (
                "nothing" if got is None else f"b{got[0]} {('valid', 'on trial', 'after a rollback')[got[1]]}")
            ran[label] = ran.get(label, 0) + 1
            if problems:
                failed[what] = list(problems)
                print(f"qemu-update cut: {what}: {'; '.join(problems)}", flush=True)
    return failed, ran, repeated


def run_all(qemu, work, shipped, hooked, update_raw, authority_raw, cuts, seed, elves=(None, None)):
    """{scenario: problems}, {scenario: what it measured} and {scenario: how often it was begun again} of the image just
    built. ``shipped``, ``hooked``: the merged flash of the image and of its copy with the hooks (None: not built); ``elves``: theirs."""
    problems, told, repeated, runs = {}, {}, {}, []
    chips = [qb.emulator(qemu, elf) if elf else qemu for elf in elves]
    for merged, scenarios, chip in ((shipped, SCENARIOS, chips[0]), (hooked, HOOKED, chips[1])):
        if merged is None:
            continue
        images = Images(merged[APP_AT:APP_AT + fwimage.whole(merged[APP_AT:APP_AT + SLOT])], update_raw, authority_raw)
        start = flash_of(merged, images.image(images.build))
        for name, scenario in scenarios.items():
            label, began = f"update_{name}", time.monotonic()
            _got, p, again, life = lived(chip, os.path.join(work, label), start, lambda life, p: scenario(life, images, p))  # noqa: B023
            problems[label], told[label] = list(p), dict(getattr(life, "told", {}), resent=life.resent,
                                                         seconds=round(time.monotonic() - began, 1))
            if again:
                repeated[label] = again
            if name == "takes":
                runs, ours = life.runs, images
            print(f"qemu-update {name}: {'ok' if not p else 'FAILED'} {told[label]}", flush=True)
            for text in p or notes_of(life):
                print(f"    {text}", flush=True)
    if cuts and not problems["update_takes"]:
        began, label = time.monotonic(), "update_power_cuts"
        failed, ran, again = power_cuts(chips[0], work, ours, runs, cuts, seed)
        problems[label] = [f"{what}: {'; '.join(p)}" for what, p in failed.items()]
        told[label] = {"cuts": cuts, "seed": seed, "after": dict(sorted(ran.items())), "writes": [len(w) for _s, w in runs],
                       "seconds": round(time.monotonic() - began, 1)}
        if again:
            repeated[label] = again
        print(f"qemu-update power cuts: {cuts} (seed {seed}), {len(failed)} failed, {again} begun again, "
              f"{told[label]['seconds']} s", flush=True)
        for what, times in sorted(ran.items()):
            print(f"    {times:4d}  {what}", flush=True)
    return problems, told, repeated


def main():
    """By hand, in the container, on the outputs of a build: python3 qemu_update.py <out folder> <cuts> <seed>."""
    import subprocess  # noqa: PLC0415
    import sys  # noqa: PLC0415

    import fwbuild  # noqa: PLC0415

    out, cuts, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])

    def read(name):
        with open(os.path.join(out, name), "rb") as fh:
            return fh.read()
    subprocess.run(["esptool", "--chip", "esp32", "merge-bin", "-o", "/merged.bin", "--pad-to-size", "4MB", "@flash_args"],
                   cwd=out, check=True, stdout=subprocess.DEVNULL)
    problems, _told, _again = run_all(fwbuild.qemu_path(), "/work_update", read("/merged.bin"), None,
                                      fwbuild.key_raw(read("verification_pub.pem")), fwbuild.key_raw(read("authority_pub.pem")),
                                      cuts, seed, (os.path.join(out, "edubotics_hat_a.elf"), None))
    return 1 if any(problems.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
