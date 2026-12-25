# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The flash of a soft board: two image slots, the slot selection of ESP-IDF v6.1.1's bootloader, the kept record
(spec B, B10; dev/CI only, never shipped).

``SoftFlash`` is what survives a power cut. ``boot`` is ``bootloader_utility.c`` with
``CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE``: at EVERY start an image on trial (PENDING_VERIFY) becomes ABORTED, the entry
with the highest sequence number that is not INVALID or ABORTED is started, NEW becomes PENDING_VERIFY, and an image that
is not whole is passed over. It checks no signature, as the chip does not (owner R2). ``begin``, ``finish``, ``select``
and ``confirm`` are ``esp_ota_ops.c``'s. Whether the real bootloader does the same is shown under QEMU
(``hat_a/tools/qemu_update.py``) and on the bench (P7), never here.

An image here has the real file's outline where the firmware and ``fwcheck`` look: the magic byte 0xE9, the app
description, ``bp_image_desc_t`` at 288, a SHA-256 at its end, and, signed, espsecure's 68-byte block. The two public keys
it is built with lie at fixed places. Keys are made by the tests, in memory.
"""

from __future__ import annotations

import hashlib
import random
import struct

SECTOR = 4096
SLOT_SIZE = 0x1E0000
DESC_AT, UPDATE_KEY_AT, AUTHORITY_KEY_AT, BODY_AT = 288, 304, 368, 432
SIGNATURE_BLOCK = 68
NO_KEY = bytes(64)
VARIANT_NAMES = {1: "prod", 2: "bench", 3: "diag"}
NEW, PENDING, VALID, INVALID, ABORTED = range(5)          # esp_ota_img_states_t
SETTLED, ON_TRIAL, UNREAD = range(3)                      # core/dfu.h BP_DFU_*: what the selection says of the running image


def new_key():
    """A throwaway P-256 key, in memory."""
    from cryptography.hazmat.primitives.asymmetric import ec  # noqa: PLC0415 - only a board that takes updates needs it

    return ec.generate_private_key(ec.SECP256R1())


def raw_public(key) -> bytes:
    """X‖Y of a private or public key: what an image carries."""
    public = key.public_key() if hasattr(key, "public_key") else key
    numbers = public.public_numbers()
    return numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")


def sign_raw(key, message: bytes) -> bytes:
    """The 64-byte r‖s over SHA-256 of ``message``."""
    from cryptography.hazmat.primitives import hashes  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import ec, utils  # noqa: PLC0415

    r, s = utils.decode_dss_signature(key.sign(message, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def verify_raw(public64: bytes, message: bytes, signature: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415
    from cryptography.hazmat.primitives import hashes  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import ec, utils  # noqa: PLC0415

    x, y = int.from_bytes(public64[:32], "big"), int.from_bytes(public64[32:], "big")
    r, s = int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    try:
        key = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
        key.verify(utils.encode_dss_signature(r, s), message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False


def make_image(build, *, variant=1, size=20_000, update_key=NO_KEY, authority_key=NO_KEY, board_kind=1, protocol=(1, 1),
               magic=b"EDBD") -> bytes:
    """An unsigned, whole image of ``size`` bytes."""
    out = bytearray(random.Random(build * 8 + variant).randbytes(size - 32))
    out[0:32] = struct.pack("<B3xI24x", 0xE9, size)
    out[32:DESC_AT] = struct.pack("<I12x32s208x", 0xABCD5432, f"b{build}-{VARIANT_NAMES.get(variant, '?')}".encode())
    out[DESC_AT:UPDATE_KEY_AT] = struct.pack("<4sIBBBB4x", magic, build, variant, board_kind, *protocol)
    out[UPDATE_KEY_AT:BODY_AT] = update_key + authority_key
    return bytes(out) + hashlib.sha256(out).digest()


def sign(image: bytes, key) -> bytes:
    """The image as espsecure's version-1 block signs it."""
    return image + bytes(4) + sign_raw(key, image)


def whole(data) -> int:
    """The length of the whole image at the start of ``data``, or 0: all the bootloader looks at."""
    if len(data) < BODY_AT or data[0] != 0xE9:
        return 0
    size = struct.unpack_from("<I", data, 4)[0]
    if not BODY_AT + 32 <= size <= len(data):
        return 0
    return size if hashlib.sha256(data[:size - 32]).digest() == bytes(data[size - 32:size]) else 0


def identity(data):
    """(variant, build) of an image."""
    return data[DESC_AT + 8], struct.unpack_from("<I", data, DESC_AT + 4)[0]


class SoftFlash:
    """Two slots, two selection entries, one record; ``running`` is the slot the last ``boot`` started."""

    def __init__(self, image: bytes, slot_size=SLOT_SIZE):
        self.slot_size = slot_size
        self.slots = [bytearray(image), bytearray()]
        self.otadata = [None, None]        # (sequence number, state): what flash_args leaves is empty
        self.marginal = {}                 # entry → what a power cut left half programmed: read as that or as nothing, by chance
        self.chance = random.Random(0)
        self.record = b""
        self.running = 0
        self.broken = set()                # operations that fail from now on: "save", "begin", "write", "select", "confirm"
        self.log = []                      # (operation, erased sectors, bytes written)
        self._written = None

    # ── the bootloader ─────────────────────────────────────────────────────
    def _read(self):
        """The two entries as this look at them finds them."""
        for i, entry in self.marginal.items():
            self.otadata[i] = entry if self.chance.random() < 0.5 else None

    def _put(self, i, entry):
        self.marginal.pop(i, None)
        self.otadata[i] = entry

    def _active(self):
        good = [i for i, e in enumerate(self.otadata) if e is not None and e[1] not in (INVALID, ABORTED)]
        return max(good, key=lambda i: self.otadata[i][0]) if good else None

    def boot(self) -> int:
        """One start of the chip: the slot whose image runs."""
        self._read()
        for i, entry in enumerate(self.otadata):
            if entry is not None and entry[1] == PENDING:
                self._put(i, (entry[0], ABORTED))
        active, start = self._active(), 0
        if active is not None:
            seq, state = self.otadata[active]
            start = (seq - 1) % 2
            if state == NEW:
                self._put(active, (seq, PENDING))
        for slot in (start, 1 - start):
            if whole(self.slots[slot]):
                if self.otadata == [None, None]:
                    self._put(0, (slot + 1, VALID))
                self.running = slot
                self._written = None
                return slot
        raise RuntimeError("a brick: neither slot holds a whole image")

    # ── what a start asks ──────────────────────────────────────────────────
    def _state(self, slot):
        for entry in self.otadata:
            if entry is not None and (entry[0] - 1) % 2 == slot:
                return entry[1]
        return None

    @property
    def image(self) -> bytes:
        """The running image, with whatever follows it in its slot."""
        return bytes(self.slots[self.running])

    def facts(self) -> dict:
        active, state = self._active(), self._state(self.running)
        variant, build = identity(self.image)
        return {"variant": variant, "build_number": build, "pending": state == PENDING,
                "trial": UNREAD if state is None else ON_TRIAL if state == PENDING else SETTLED,
                "other_aborted": self._state(1 - self.running) in (INVALID, ABORTED),
                # what the tests ask: does the next start take the other slot
                "other_selected": active is not None and (self.otadata[active][0] - 1) % 2 != self.running}

    # ── the update functions ───────────────────────────────────────────────
    def _does(self, name, sectors=0, size=0) -> bool:
        self.log.append((name, sectors, size))
        return name not in self.broken

    def save(self, record: bytes) -> bool:
        if not self._does("save", 0, len(record)):
            return False
        self.record = bytes(record)
        return True

    def _name_running(self) -> bool:
        """hal_update.c::name_running: both entries name the running image, the one that does so now written last."""
        self._read()
        active, there = self._active(), [i for i in range(2) if self.otadata[i] is not None]
        own = max((i for i in there if (self.otadata[i][0] - 1) % 2 == self.running), key=lambda i: self.otadata[i][0], default=None)
        if own is not None and self.otadata[own][1] in (NEW, PENDING):
            return False                   # on trial: this would confirm it
        seq = max((self.otadata[i][0] for i in there), default=0)
        first = 1 - own if own is not None else 1 - active if active is not None else 0
        for i in (first, 1 - first):
            seq += 1 if seq % 2 == self.running else 2
            self._writing = i, (seq, VALID)
            if not self._does("begin", 1, 32):
                return False
            self._put(*self._writing)
        return True

    def begin(self) -> bool:
        if not self._name_running():
            return False
        self._written = 0
        return True

    def write(self, data: bytes) -> bool:
        if self._written is None:
            self.log.append(("write", 0, 0))   # ESP_ERR_NOT_FOUND: nothing was begun
            return False
        at, slot = self._written, self.slots[1 - self.running]
        first = -(-at // SECTOR)
        sectors = -(-(at + len(data)) // SECTOR) - first
        if not self._does("write", sectors, len(data)):
            return False
        if len(slot) < self.slot_size:
            slot.extend(b"\xff" * (self.slot_size - len(slot)))
        for k in range(first, first + sectors):
            slot[k * SECTOR:(k + 1) * SECTOR] = b"\xff" * SECTOR
        slot[at:at + len(data)] = data
        self._written = at + len(data)
        return True

    def digest(self) -> bytes:
        return hashlib.sha256(self.slots[1 - self.running][:self._written]).digest()

    def finish(self) -> bool:
        """esp_ota_end: whole, and signed with the key the RUNNING image carries."""
        self._does("finish")
        self._written = None
        slot = self.slots[1 - self.running]
        size = whole(slot)
        block = bytes(slot[size:size + SIGNATURE_BLOCK])
        return bool(size) and block[:4] == bytes(4) and verify_raw(self.image[UPDATE_KEY_AT:UPDATE_KEY_AT + 64],
                                                                   bytes(slot[:size]), block[4:])

    def abort(self) -> None:
        self._written = None

    def wipe(self) -> bool:
        slot = self.slots[1 - self.running]
        if slot[:4] in (b"", b"\xff" * 4):
            return True
        if not self._does("wipe", 1):
            return False
        slot[:SECTOR] = b"\xff" * SECTOR
        return True

    def select(self) -> bool:
        if not self._does("select", 1, 32):
            return False
        self._put(*self._selecting())
        return True

    def _selecting(self):
        """(entry, what it says) of the other slot's selection."""
        active, other = self._active(), 1 - self.running
        if active is None:
            return 0, (other + 1, NEW)
        if (self.otadata[active][0] - 1) % 2 == other:
            return active, (self.otadata[active][0], NEW)
        return 1 - active, (self.otadata[active][0] + 1, NEW)

    def confirm(self) -> bool:
        active = self._active()
        if (0 if active is None else (self.otadata[active][0] - 1) % 2) != self.running:
            return self._name_running()    # our entry cannot be read any more; a confirmed image needs no way back
        if not self._does("confirm", 1, 32) or active is None:
            return False
        self._put(active, (self.otadata[active][0], VALID))
        return True

    def authority_signed(self, message: bytes, signature: bytes) -> bool:
        return verify_raw(self.image[AUTHORITY_KEY_AT:AUTHORITY_KEY_AT + 64], message, signature)


class CutFlash(SoftFlash):
    """A flash whose ``cut_in``-th operation from now, or the next one of that name, is the last before the power is gone:
    done in part, and ``cut_at`` its name. Until the next start nothing more is written, whatever is still asked for. ``seen(name)`` is called before each; ``wrong`` keeps a call
    that the chip's functions would refuse."""

    def __init__(self, image, rng):
        super().__init__(image)
        self.rng, self.cut_in, self.dead, self.seen, self.wrong = rng, None, False, None, None
        self.cut_at = None

    def write(self, data):
        if self._written is None:
            self.wrong = "a write without a begun update"
            return False
        return super().write(data)

    def _does(self, name, sectors=0, size=0):
        if self.seen is not None:
            self.seen(name)
        if self.cut_in is not None and not self.dead:
            self.cut_in = self.cut_in - 1 if isinstance(self.cut_in, int) else self.cut_in
            if self.cut_in == name or self.cut_in == 0:
                self.dead, self.cut_at = True, name
                self._tear(name)
        return super()._does(name, sectors, size) and not self.dead

    def _tear(self, name):
        rng, active = self.rng, self._active()
        if name == "write":
            slot = self.slots[1 - self.running]
            at = self._written or 0
            for k in range(at, min(at + 512, len(slot))):
                slot[k] &= rng.randrange(256)
        elif name == "select" and rng.random() < 0.7:
            i, entry = self._selecting()
            self._put(i, None)                           # erased, not yet written; or written so far that it reads either way
            if rng.random() < 0.5:
                self.marginal[i] = entry
        elif name == "begin" and rng.random() < 0.7:
            i, entry = self._writing
            self._put(i, None)
            if rng.random() < 0.5:
                self.marginal[i] = entry
        elif name == "confirm" and active is not None and rng.random() < 0.7:
            self._put(active, None)                      # erased, not yet written
