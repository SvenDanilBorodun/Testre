# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An update of the HAT's firmware from the bench, frame by frame with its times, and the checklist's items about updates
and the provisioning gate (spec B, B10; appendix proofs §2 P7 and HIL).

``Sender`` is slower and plainer than the arm link's ``dfu.py`` on purpose: one try of everything, so that a late answer is
a number and not a second send. ``ITEMS`` are three of ``hil_checklist.py``'s. No key is read here: images come signed
(``p7_ota_power_cut.py --prepare``), and the provisioning authority's signature comes from the host's openssl, which alone
gets the key's path.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile

from . import hat_arm
from .hat_arm import G, STATE_NAME, BenchStop, NotDone, code_name

_HAT_A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware", "hat_a")
for _p in (_HAT_A, os.path.join(_HAT_A, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fwimage  # noqa: E402
import sig_der_to_raw  # noqa: E402

CHUNK = 512
CHUNK_BAR_S = G.ACK_RULES["DFU_DATA"]["deadline_ms"] / 1000     # after it the arm link sends the chunk again
END_BAR_S = G.ACK_RULES["DFU_END"]["deadline_ms"] / 1000
UNLOCK_BAR_S = G.ACK_RULES["PROV_UNLOCK"]["deadline_ms"] / 1000
ANSWER_S = 10.0                      # how long an answer is waited for, to measure one that is too late
RESTART_S = 15.0
RESTART_MOVES_S = 2.0                # a restart moves the start by the time the board ran before and was off; a late STATE by 0.4 s
CONFIRM_S = 10.0
LOCKOUT_S = 2.0                      # of the provisioning gate, after a start and after a wrong signature
QUIET_S = 5.0
CHALLENGES, REBOOTS = 1_000, 20
PROVISION = b"EDUBOTICS-PROVISION-V1"
PING, READ, WRITE, GOAL_POSITION = 1, 2, 3, 42


RESETS = {1: "switched on", 3: "its own program", 4: "a panic", 5: "the interrupt watchdog", 6: "the task watchdog", 7: "another watchdog",
          9: "a weak supply"}         # esp_reset_reason_t


def reset_name(reason: int) -> str:
    return RESETS.get(reason, f"reset reason {reason}")


def image_build(data: bytes) -> int:
    return int.from_bytes(data[fwimage.DESC_AT + 4:fwimage.DESC_AT + 8], "little")


class Sender:
    def __init__(self, arm):
        self.arm = arm
        self.chunk_s, self.end_s = 0.0, None        # the longest wait for a chunk's ACK; DFU_END's
        self.erases = []                            # the waits for the chunks that began a sector

    def ask(self, name, **fields):
        """The answer's name, None when none came within ``ANSWER_S``; and the time it took."""
        sent = self.arm.clock.now()
        got = self.arm.do(name, within_s=ANSWER_S, **fields)
        return got, self.arm.clock.now() - sent

    def begin(self, data):
        self.arm.run(1.0, until=lambda: STATE_NAME[self.arm.state()["kernel_state"]] != "update")   # one just refused is left
        return self.ask("DFU_BEGIN", size=len(data), sha256=hashlib.sha256(data).digest(), build_number=image_build(data))[0]

    def offer(self, data):
        """What the board says to an update before it takes it: to a bench it answers with the first chunk."""
        got = self.begin(data)
        return self.ask("DFU_DATA", offset=0, data=data[:CHUNK])[0] if got == "ok" else got

    def data(self, data, each=lambda at: None):
        for at in range(0, len(data), CHUNK):
            each(at)
            got, took = self.ask("DFU_DATA", offset=at, data=data[at:at + CHUNK])
            if got != "ok":
                return got
            self.chunk_s = max(self.chunk_s, took)
            if at % 4096 == 0:
                self.erases.append(took)
        return "ok"

    def end(self):
        got, self.end_s = self.ask("DFU_END")
        return got

    def install(self, data, each=lambda at: None):
        """The whole image; the first answer that is not ``ok``."""
        got = self.begin(data)
        got = self.data(data, each) if got == "ok" else got
        return self.end() if got == "ok" else got

    def restart(self):
        """REBOOT and the next start's HELLO_ACK."""
        before = self.arm.hello["boot_id"]
        self.arm.must("REBOOT")
        end = self.arm.clock.now() + RESTART_S
        while True:
            ack = self.arm.connect(within_s=RESTART_S)
            if ack["boot_id"] != before:
                return ack
            if self.arm.clock.now() > end:
                raise BenchStop("the board did not restart after REBOOT")

    def confirm(self):
        """The image on trial: confirmed once the board has run its 100 cycles."""
        end = self.arm.clock.now() + CONFIRM_S
        self.arm.state()
        while True:
            got, _took = self.ask("DFU_CONFIRM", build_number=self.arm.hello["build_number"])
            if got != "dfu_state" or self.arm.clock.now() > end:
                return got
            self.arm.run(0.2)

    def times(self):
        erases = sorted(self.erases)
        return {"chunk_worst_ms": round(self.chunk_s * 1000, 1), "end_ms": None if self.end_s is None else round(self.end_s * 1000),
                "erase_median_ms": round(erases[len(erases) // 2] * 1000, 1) if erases else None}

    def late(self):
        """What came later than the arm link waits for it."""
        out = []
        if self.chunk_s > CHUNK_BAR_S:
            out.append(f"a chunk was answered after {self.chunk_s * 1000:.0f} ms, the arm link sends it again after {CHUNK_BAR_S * 1000:.0f}")
        if self.end_s is not None and self.end_s > END_BAR_S:
            out.append(f"the check of the image took {self.end_s:.1f} s, the arm link waits {END_BAR_S:.0f} s")
        return out


def longest_flash_us(heard):
    """The longest flash operation in µs of the board's own clock, None when nothing shows one; from above, by less than two
    cycles: a flash write stops both cores, so the bus task's next cycle comes late by as much, and that is what the task
    watchdog sees. ``heard``: [(arrival s, name, fields)]. Two STATEs whose cycle numbers follow each other lost none
    between them, unless the board has started again: then the moment it was switched on, as its clock tells, has moved.
    Where the board probes its arm a cycle is late as well: at DFU_BEGIN, whose STATE says ``update`` already, and every
    second beside an arm that is not well."""
    longest, last, settled = None, None, None        # settled: the kernel's state in two STATEs that follow each other
    for at, name, fields in heard:
        if name != "STATE":
            continue
        began, state = at - fields["board_us"] / 1e6, fields["kernel_state"]
        follows = last is not None and fields["cycle"] == last["cycle"] + 1 and began - last_began < RESTART_MOVES_S
        if follows and STATE_NAME[state] in ("limp", "update") and state == settled:
            gap = fields["board_us"] - last["board_us"]
            if gap > 2 * hat_arm.TICK_US:
                longest = max(longest or 0, gap)
        settled = state if follows and state == last["kernel_state"] else None
        last, last_began = fields, began
    return longest


# ── the checklist's items: (numbers, [failures], raw rows) ───────────────────
def dfu_signature(items):
    """What is not signed by the release key is refused, by the chip's own check, and never starts; nor is an older image taken."""
    arm = items.arm
    items.limp()
    ack = arm.hello
    path = getattr(items.args, "image", None)
    if not path:
        raise NotDone("name the image this board runs: --image build/prod/edubotics_hat_a.bin")
    with open(path, "rb") as fh:
        own = fh.read()
    if image_build(own) != ack["build_number"]:
        raise NotDone(f"{path} is build {image_build(own)}, the board runs {ack['build_number']}")
    newer = fwimage.changed(own, build=ack["build_number"] + 1)
    stranger = fwimage.new_key()
    cases = {"unsigned": newer, "zeros for a signature": newer + bytes(68), "a foreign key": fwimage.signed(newer, stranger)}
    failures, numbers, sender = [], {}, Sender(arm)
    for name, data, want in [(name, data, "dfu_signature") for name, data in cases.items()] + [("the same build again", own, "downgrade")]:
        got = sender.install(data)
        numbers[name] = got
        if got != want:
            failures.append(f"{name}: answered {got}, not {want}")
        if STATE_NAME[arm.state()["kernel_state"]] == "update":
            failures.append(f"{name}: the board is still in its update")
    after = sender.restart()
    if (after["build_number"], after["ota_state"]) != (ack["build_number"], G.OTA_STATE_VALID):
        failures.append(f"after the restart build {after['build_number']} runs (state {after['ota_state']})")
    return dict(numbers, **sender.times()), failures + sender.late(), []


def challenge(arm):
    mark = arm.mark()
    got = arm.do("PROV_CHALLENGE", within_s=ANSWER_S)
    told = arm.named("PROV_CHALLENGE_ACK", mark)
    if got == "ok" and not told:
        raise BenchStop("PROV_CHALLENGE was accepted and no nonce came")
    return got, told[-1] if told else None


def challenge_message(told):
    return bytes(told["nonce"]) + bytes(told["mac"]) + told["counter"].to_bytes(4, "little") + PROVISION


def signature(key, told):
    """The authority's r‖s over a challenge, by the host's openssl; nothing else sees the key's path."""
    with tempfile.TemporaryDirectory() as folder:
        name = os.path.join(folder, "challenge")
        with open(name, "wb") as fh:
            fh.write(challenge_message(told))
        done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, name], capture_output=True)  # noqa: S603, S607
    if done.returncode:
        raise NotDone("openssl did not sign the challenge: is the medium mounted, the passphrase right?")
    return sig_der_to_raw.der_to_raw(done.stdout)


def passthrough_idle(items):
    """A signature that is not the authority's opens nothing. Unlocked and left alone for 5 s: the board neither restarts nor
    locks, and lets no register through that the provisioning does not write; a reset is what ends it."""
    arm = items.arm
    items.limp()
    key = getattr(items.args, "authority_key", None)
    if not key:
        raise NotDone("name the provisioning authority's key on its medium: --authority-key <path>")
    arm.run(LOCKOUT_S + 0.5)
    got, told = challenge(arm)
    if got != "ok":
        return {}, [f"PROV_CHALLENGE was answered {got}"], []
    good, failures, waits = signature(key, told), [], []

    def unlock(sig):
        sent = arm.clock.now()
        got = arm.do("PROV_UNLOCK", within_s=ANSWER_S, sig=sig)
        waits.append(arm.clock.now() - sent)
        if waits[-1] > UNLOCK_BAR_S:
            failures.append(f"the check of a signature took {waits[-1]:.1f} s, the provisioning waits {UNLOCK_BAR_S:.0f} s")
        return got
    got = unlock(good[:-1] + bytes([good[-1] ^ 1]))
    if got != "bad_signature" or STATE_NAME[arm.state()["kernel_state"]] == "passthrough":
        failures.append(f"PROV_UNLOCK with one wrong bit in the signature was answered {got}, not bad_signature")
    arm.run(LOCKOUT_S + 0.5)
    got, told = challenge(arm)
    if got != "ok":
        return {}, [*failures, f"PROV_CHALLENGE after a wrong signature was answered {got}"], []
    got = unlock(signature(key, told))
    if got != "ok":
        return {}, [*failures, f"PROV_UNLOCK with the authority's signature was answered {got}"], []
    boot = arm.hello["boot_id"]
    arm.beating = False
    arm.run(QUIET_S)

    def packet(instruction, *parameters):
        body = bytes([1, len(parameters) + 2, instruction, *parameters])
        mark = arm.mark()
        got = arm.do("PASSTHROUGH", timeout_ms=50, expected_replies=1, pkt=b"\xff\xff" + body + bytes([~sum(body) & 0xFF]))
        replies = arm.named("PASSTHROUGH_REPLY", mark)
        return got, bytes(replies[0]["bytes"]) if replies and replies[0]["n_replies"] == 1 else None
    got, reply = packet(PING)
    if got != "ok" or reply is None:
        failures.append(f"after {QUIET_S:.0f} s without a word a PING was answered {got}, reply {reply}")
    got, reply = packet(READ, GOAL_POSITION, 2)
    if got != "ok" or reply is None or len(reply) != 8:
        failures.append(f"servo 1's goal was not read: {got}, reply {reply}")
    else:                                            # the goal it already has: harmless on a gate that lets it through
        got, _reply = packet(WRITE, GOAL_POSITION, *reply[5:7])
        if got != "passthrough_forbidden":
            failures.append(f"a write of servo 1's goal position was answered {got}, not passthrough_forbidden")
    arm.do("PASSTHROUGH_END")
    ack = arm.connect(within_s=RESTART_S)
    if ack["boot_id"] == boot:
        failures.append("PASSTHROUGH_END did not restart the board")
    if STATE_NAME[ack["kernel_state"]] == "passthrough":
        failures.append("the gate is still open after the restart")
    return {"quiet_s": QUIET_S, "unlock_ms": round(max(waits) * 1000)}, failures, []


def prov_nonces(items):
    """1 000 challenges over 20 restarts: no nonce twice, and the counter only goes up."""
    arm, seen, failures, counters = items.arm, {}, [], []
    items.limp()
    sender = Sender(arm)
    for reboot in range(REBOOTS):
        if reboot:
            sender.restart()
        arm.run(LOCKOUT_S + 0.5)
        for k in range(CHALLENGES // REBOOTS):
            got, told = challenge(arm)
            if got != "ok":
                return {"challenges": len(seen)}, [f"challenge {k} after restart {reboot} was answered {got}"], []
            nonce = bytes(told["nonce"])
            if nonce in seen:
                failures.append(f"the nonce of challenge {seen[nonce]} came again at {(reboot, k)}")
            seen[nonce] = (reboot, k)
            counters.append(told["counter"])
    if any(b <= a for a, b in zip(counters, counters[1:])):
        failures.append("the counter did not go up with every challenge")
    ones = sum(bin(byte).count("1") for nonce in seen for byte in nonce) / (len(seen) * 256)
    if not 0.49 < ones < 0.51:                       # 256 000 fair bits lie within 0.4 % with six sigma
        failures.append(f"{ones:.3f} of the nonces' bits are ones")
    return {"challenges": len(seen), "restarts": REBOOTS - 1, "ones": round(ones, 4)}, failures, []


ITEMS = {"dfu-signature": dfu_signature, "passthrough-idle": passthrough_idle, "prov-nonces": prov_nonces}


def add_arguments(parser):
    parser.add_argument("--image", default=None, help="dfu-signature: the unsigned image this board runs (build/prod/edubotics_hat_a.bin)")
    parser.add_argument("--authority-key", default=None, help="passthrough-idle: the provisioning authority's key, on its medium")


__all__ = ["ITEMS", "Sender", "add_arguments", "code_name", "hat_arm"]
