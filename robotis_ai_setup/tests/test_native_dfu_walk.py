# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Random lives of a board that takes updates (spec B, B10): the firmware's own core on the soft board, against rules written
here without looking at it.

A life is a few hundred steps, each drawn by a seed: commands of the update in and out of order, twice, with a wrong offset or
length; images of every bad kind; two hosts that take the session from each other; the arm switched on, off and by hand, its
plugs and its 12 V pulled and put back; the BOOT key; time, up to beyond the update's 30 s; a restart for any reason, and a
power cut in the middle of any flash operation, which leaves it done in part, or reading now one way and now another. After
every step ``Rules`` must hold. Every life ends with what a teacher can do:
switch it off and on, and update again; that must always work.

Until 2026-12-24 this walk took two things for granted, and so walked past a release banned for ever by a pulled plug: that a
REBOOT under a trial speaks against the image, and that the arm always answers. A rule here is only as good as the question
who caused what; ``strike`` asks it.

``EDUBOTICS_UPDATE_LIVES=<n>`` runs that many lives (``EDUBOTICS_UPDATE_SEED``: the first one's seed). A failure names its
seed and its last steps.
"""

from __future__ import annotations

import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from edubotics_devboard.update_rig import CHUNK, UpdateRig  # noqa: E402

LIVES = int(os.environ.get("EDUBOTICS_UPDATE_LIVES", "60"))
SEED = int(os.environ.get("EDUBOTICS_UPDATE_SEED", "1"))
STEPS = 160
SIZE = 3_000                # small images: six chunks
POWERON, SW, PANIC, TASK_WDT, BROWNOUT = 1, 3, 4, 6, 9
OF_THE_IMAGE = {SW, PANIC, TASK_WDT}                     # with nobody asking for it, the image has ended its trial itself
TRIALS = 3
ARM = frozenset(range(1, 7))
FLASH_STATES = {"update", "passthrough", "limp", "hold", "bus_silent", "provision_fault", "boot_probing", "mixed_torque"}


def death(rng):
    """How an image dies at its start."""
    return rng.choice((PANIC, TASK_WDT, SW))


class Life:
    """One board and what happens to it."""

    def __init__(self, seed, **kw):
        self.rng = rng = random.Random(seed)
        self.seed, self.steps, self.what = seed, 0, []
        self.key, self.stranger = KEYS
        self.good, self.bad, self.crashing = {}, set(), set()
        self.rig = UpdateRig.__new__(UpdateRig)
        self.rig.key, self.rig.authority, self.rig.stranger = self.key, self.key, self.stranger
        self.flash = F.CutFlash(self.image(1), rng)
        self.rig.flash = self.flash
        super(UpdateRig, self.rig).__init__(fs.v1_arm(present=HOME, torque=False, gravity=False), variant=1, flash=self.flash,
                                            trace=False, **kw)
        self.rig.nonce = rng.randrange(1, 1 << 30)
        self.sb = self.rig.sb
        self.images = self.sb.images
        # the rules' own memory
        self.confirmed, self.banned, self.began, self.sent = 1, set(), None, 0
        self.struck = (None, 0)                             # the image that ended its last trial itself, and how many
        self.flash.chance = rng
        self.arm_was_well = True                            # when the update that is on trial began
        self.hits = {}
        self.flash.seen = self.flash_rule
        self.rig.hello(1)

    def image(self, build, **kw):
        return F.make_image(build, update_key=F.raw_public(self.key), authority_key=F.raw_public(self.key), size=SIZE, **kw)

    def signed(self, build):
        if build not in self.good:
            self.good[build] = F.sign(self.image(build), self.key)
        return self.good[build]

    # ── the rules ──────────────────────────────────────────────────────────
    def fail(self, text):
        raise AssertionError(f"seed {self.seed}, step {self.steps}: {text}\n    " + "\n    ".join(self.what[-14:]))

    def rule(self, holds, text):
        if not holds:
            self.fail(text)

    def flash_rule(self, name):
        """Called from inside the core, where an exception would be lost: what is wrong is kept for ``after``."""
        view = self.sb.view()
        if view["state_name"] not in FLASH_STATES:
            self.flash.wrong = f"{name} in {view['state_name']}"
        elif name in ("begin", "write", "finish", "select") and view["torque_read_mask"] and not self.by_hand:
            self.flash.wrong = f"{name} with a servo under power: {view['torque_read_mask']:#x}"

    def pending(self):
        return self.flash.facts()["pending"]

    def after(self):
        """What holds after every step."""
        self.rule(self.flash.wrong is None, self.flash.wrong)
        facts = self.flash.facts()
        build, slot = facts["build_number"], self.flash.image
        self.rule(build == 1 or slot[:len(self.signed(build))] == self.signed(build), f"build {build} runs, and it is not ours")
        self.rule(build >= self.confirmed or not facts["pending"], "an older image on trial")
        self.rule(build == self.confirmed or facts["pending"] or build < self.confirmed and self.lost_confirm,
                  f"build {build} runs confirmed; the last confirm was of {self.confirmed}")

    def strike(self, build):
        """An image has ended its trial by itself."""
        self.struck = (build, self.struck[1] + 1 if self.struck[0] == build else 1)
        if self.struck[1] == TRIALS:
            self.banned.add(build)
            self.struck = (None, 0)

    lost_confirm = False
    by_hand = False         # a servo was switched on beside the board since the update began, or where the board could not know it

    # ── restarts ───────────────────────────────────────────────────────────
    def restart(self, reason, why):
        was, trial = self.flash.facts(), self.pending()
        torn, self.flash.dead, self.flash.cut_in = self.flash.dead, False, None
        starts = len(self.sb.resets)
        self.sb.reset(reason)
        now = self.flash.facts()
        self.note(f"restart {why}: b{was['build_number']}{' on trial' if trial else ''} -> b{now['build_number']}"
                  f"{' on trial' if now['pending'] else ''}")
        if trial and not torn:
            self.rule(now["build_number"] != was["build_number"], "an image on trial started twice")
        if trial and reason in OF_THE_IMAGE and not self.flash.dead and self.awaited:
            self.strike(was["build_number"])
        if now["build_number"] in self.crashing:
            self.fail(f"b{now['build_number']} crashes at every start, and it runs")
        if len(self.sb.resets) > starts + 1 and not self.flash.dead and self.awaited:
            self.strike(self.installed)                     # started by this very restart, and gone again
        self.awaited = self.awaited and self.pending()
        if now["build_number"] < self.confirmed:
            self.rule(torn or self.lost_confirm, f"fell back from the confirmed b{self.confirmed} to b{now['build_number']}")
            self.lost_confirm = True
        self.began, self.sent = None, 0

    installed = None

    def note(self, text):
        self.what.append(text)

    def hit(self, name):
        self.hits[name] = self.hits.get(name, 0) + 1

    # ── the steps ──────────────────────────────────────────────────────────
    def step(self):
        self.steps += 1
        rng = self.rng
        name = rng.choices(("begin", "data", "end", "confirm", "reboot", "hello", "arm", "time", "restart", "cut", "key", "hand", "plug", "insist", "spoil"),
                           (10, 40, 9, 9, 5, 4, 6, 9, 4, 5, 1, 2, 3, 3, 1))[0]
        getattr(self, "do_" + name)()
        if self.flash.dead:
            self.hit("cut in " + self.flash.cut_at)
            self.restart(POWERON, f"after a cut in {self.flash.cut_at}")
        self.after()

    def ask(self, name, **fields):
        got = self.rig.ask(name, **fields)
        self.note(f"{name} {({k: v for k, v in fields.items() if k not in ('data', 'sha256')})}: {got}")
        if got is not None:
            self.hit(f"{name} {got[0]}")
        return got

    def candidate(self):
        """(name, bytes, the build it is sent as)."""
        rng = self.rng
        nxt = max([self.confirmed, *self.good, *self.crashing]) + 1 if rng.random() < 0.5 else self.confirmed + 1
        kind = rng.choices(("good", "old", "unsigned", "stranger", "flipped", "bench", "board", "lie", "crash", "again"),
                           (12, 2, 2, 1, 2, 2, 2, 1, 3, 9 if self.struck[0] else 3))[0]
        if kind == "good" and nxt not in self.crashing:
            return kind, self.signed(nxt), nxt
        if kind == "crash" and nxt not in self.good:
            self.crashing.add(nxt)
            self.images[nxt] = {"crash": death(rng)}
            return kind, F.sign(self.image(nxt), self.key), nxt
        if kind == "again" and (self.banned or self.crashing or self.struck[0]):
            build = self.struck[0] if self.struck[0] and (rng.random() < 0.8 or not self.banned | self.crashing) else rng.choice(
                sorted(self.banned | self.crashing))
            return kind, self.good.get(build) or F.sign(self.image(build), self.key), build
        if kind == "old":
            build = rng.randrange(1, self.confirmed + 1)
            return kind, F.sign(self.image(build), self.key), build
        image = self.image(nxt, **{"bench": {"variant": 2}, "board": {"board_kind": 2}}.get(kind, {}))
        if kind == "unsigned":
            return kind, image + bytes(68), nxt
        if kind == "stranger":
            return kind, F.sign(image, self.stranger), nxt
        data = bytearray(F.sign(image, self.key))
        if kind == "flipped":
            data[rng.randrange(400, len(data))] ^= 1 << rng.randrange(8)
        return kind if kind in ("flipped", "bench", "board", "lie") else "lie", bytes(data), nxt + (kind not in ("flipped", "bench", "board"))

    def do_insist(self):
        """An app that offers the same image again and again: one that crashes at its start, or a good one whose trial somebody
        ends each time, with a REBOOT or by the power switch."""
        ends = self.rng.choice(("a crash", "a REBOOT", "a switch"))
        build = (self.struck[0] if ends == "a crash" else None) or max([self.confirmed, *self.good, *self.crashing]) + 1
        if ends == "a crash" and build not in self.good and build not in self.crashing:
            self.crashing.add(build)
            self.images[build] = {"crash": death(self.rng)}
        data = self.good.get(build) or F.sign(self.image(build), self.key) if ends == "a crash" else self.signed(build)
        for _ in range(TRIALS + 1):
            self.rig.hello(1)
            self.ask("TORQUE_OFF", mask=0x3F)
            self.sb.run_cycles(12)
            self.do_begin(("again", data, build), then=False)
            while self.began and self.sent < -(-len(data) // CHUNK) and not self.flash.dead:
                self.do_data(whole=True, then=False)
            if self.began and not self.flash.dead:
                self.do_end(then=False)
            if self.flash.dead:
                return
            for _start_and_end in range(2):
                if self.pending() and ends == "a switch":
                    self.restart(self.rng.choice((POWERON, BROWNOUT)), "somebody's")
                    self.rig.hello(1)
                elif self.pending() or self.flash.facts()["other_selected"]:
                    self.do_reboot()

    def do_begin(self, candidate=None, then=True):
        """``then``: what most hosts do next follows at once."""
        kind, data, build = candidate or self.candidate()
        self.starts()
        view, facts = self.sb.view(), self.flash.facts()
        got = self.rig.begin(data, build)
        self.note(f"DFU_BEGIN {kind} b{build} in {view['state_name']}: {got}")
        if got is None:
            return
        self.hit(f"BEGIN {got[0]}")
        if got[0] == "ok":
            self.rule(build > self.confirmed or self.lost_confirm, f"b{build} after b{self.confirmed}")
            self.rule(build not in self.banned, f"b{build} failed here before")
            self.rule(not facts["pending"] and self.selected_in != len(self.sb.resets), "an update while another image is undecided")
            on = [sid for sid in range(1, 7) if self.sb.bus.torque(sid)]
            self.rule(not self.met & set(on), f"an update of an arm under power: servos {on}")
            unknown = self.met & self.unplugged
            self.rule(not unknown, f"an update, and servos {sorted(unknown)} say nothing any more")
            self.by_hand = bool(on)                             # behind a data line that was gone since the start: nobody could know
            self.began, self.sent = (kind, data, build), 0
            self.well_at_begin = not self.unplugged
            if then and self.rng.random() < 0.6:                    # most updates are meant to end well
                self.do_data(whole=True)
        elif got[0] == "dfu_state":
            on = [sid for sid in range(1, 7) if self.sb.bus.torque(sid)]
            self.rule(view["state_name"] not in ("limp", "bus_silent", "provision_fault") or on or view["torque_mask"] or self.perhaps_met & self.unplugged,
                      f"a limp arm that answers whole is refused in {view['state_name']}")
        elif got[0] == "dfu_rejected" and not self.flash.dead:
            self.rule(build in self.banned, f"b{build} is banned, and it has not ended {TRIALS} trials by itself")

    def do_data(self, whole=False, then=True):
        if self.began is None:
            self.ask("DFU_DATA", offset=0, data=bytes(CHUNK))
            return
        _kind, data, _build = self.began
        rng, chunks = self.rng, -(-len(data) // CHUNK)
        for _ in range(chunks + 2 if whole else rng.choice((1, 1, 2, chunks, chunks))):
            if self.sent == chunks:
                break
            how = rng.choices(("next", "again", "skip", "short"), (30, 1, 1, 1))[0]
            k = min(self.sent + {"again": -1, "skip": 1}.get(how, 0), chunks - 1)
            if k < 0:
                continue
            piece = data[k * CHUNK:(k + 1) * CHUNK]
            got = self.ask("DFU_DATA", offset=k * CHUNK, data=piece[:-1] if how == "short" and len(piece) > 1 else piece)
            if got is None or self.flash.dead:
                return
            if got[0] == "ok":
                self.rule(k == self.sent and how != "short", f"chunk {k} taken, {self.sent} was due ({how})")
                self.sent += 1
                if k == 0:
                    slot, names = self.flash.running, [e and (e[0] - 1) % 2 for e in self.flash.otadata]
                    self.rule(names == [slot, slot] and not self.flash.marginal,
                              f"what is written now can be started: the selection says {self.flash.otadata} {self.flash.marginal}, slot {slot} runs")
            elif got[0] == "dfu_offset":
                self.rule(got[1] == self.sent, f"the board waits for chunk {got[1]}, it has {self.sent}")
            else:
                if got[0] not in ("bad_length", "busy"):
                    self.began, self.sent = None, 0
                return
        if then and self.sent == chunks and rng.random() < 0.7:
            self.do_end()

    def do_end(self, then=True):
        began, sent = self.began, self.sent
        got = self.ask("DFU_END")
        if self.flash.dead and self.flash.cut_at == "select":
            self.on_trial(began[2])                         # the selection was cut: it may be readable all the same
        if got is None or self.flash.dead:
            return
        if got[0] == "ok":
            self.rule(began is not None and sent == -(-len(began[1]) // CHUNK), "an image that is not there whole")
            self.rule(began[0] in ("good", "crash", "again"), f"an image nobody may start: {began[0]}")
            self.on_trial(began[2])
            self.selected_in = len(self.sb.resets)
            if not then:
                return
            if self.rng.random() < 0.2:
                self.do_plug()
            if self.rng.random() < 0.7:
                self.do_reboot() if self.rng.random() < 0.6 else self.do_restart()
                if self.pending() and self.rng.random() < 0.5:
                    self.sb.run_cycles(120)
                    self.do_confirm()
        elif got[0] not in ("dfu_offset", "busy", "dfu_state"):
            self.began, self.sent = None, 0

    awaited = False         # an image was selected, and no start has ended without it: one whose cut selection is read only
                            # later has a trial nobody waits for, and that one does not count

    def on_trial(self, build):
        self.installed, self.arm_was_well, self.awaited = build, self.well_at_begin, True
        if self.struck[0] is not None and build > self.struck[0]:
            self.struck = (None, 0)                          # a newer build: the older one begins at nothing

    def do_confirm(self):
        facts, pending = self.flash.facts(), self.pending()
        build = facts["build_number"] if self.rng.random() < 0.9 else facts["build_number"] + 1
        cycles = self.sb.view()["cycle"]
        got = self.ask("DFU_CONFIRM", build_number=build)
        # cut in the save that follows it, the confirm itself is done: the next start writes the record
        if got is not None and got[0] == "ok" and (not self.flash.dead or self.flash.cut_at == "save"):
            self.rule(build == facts["build_number"], "a confirm of another build")
            self.rule(not pending or cycles + 2 >= 100, f"confirmed after {cycles} cycles")
            self.confirmed, self.lost_confirm = max(self.confirmed, build), False if pending else self.lost_confirm
            if pending:
                self.struck = (None, 0)
        if got is not None and got[0] == "dfu_unconfirmed":
            self.rule(self.arm_was_well and (self.unplugged or self.plugged_in_us > self.sb.clock.now_us - 1_500_000),
                      "not confirmed, and the arm answers no worse than when the update began")

    def do_reboot(self):
        trial, was, starts = self.pending(), self.flash.facts(), len(self.sb.resets)
        got = self.ask("REBOOT")
        if got is None or got[0] != "ok":
            return
        now = self.flash.facts()
        self.note(f"REBOOT: b{was['build_number']} -> b{now['build_number']}")
        if trial:
            self.rule(now["build_number"] != was["build_number"], "an image on trial started twice")
        # else the power went while the verdict was written: the image gets one more trial
        if len(self.sb.resets) > starts + 1 and not self.flash.dead and self.awaited:
            self.strike(self.installed)
        self.awaited = self.awaited and self.pending()
        self.rule(now["build_number"] not in self.crashing, "an image that crashes at every start runs")
        self.began, self.sent = None, 0
        if self.rng.random() < 0.8 and not self.flash.dead:
            self.rig.hello(1)                               # as a host does; without it the board answers nobody

    def do_hello(self):
        self.rig.hello(self.rng.choice((1, 1, 4)))
        self.began, self.sent = None, 0
        self.note("HELLO")

    def do_arm(self):
        name, fields = self.rng.choice((("ENERGISE", {}), ("TORQUE_OFF", {"mask": 0x3F}), ("STOP", {"kind": 1}), ("MODE", {"mode": 0}),
                                        ("CLEAR_LATCH", {"mask": 0xFFFF})))
        self.ask(name, **fields)

    def do_time(self):
        cycles = self.rng.choices((1, 5, 50, 120, 3_100), (6, 6, 6, 12, 1))[0]
        if self.rng.random() < 0.7:
            self.rig.h.heartbeat()
        self.sb.run_cycles(cycles)
        self.note(f"{cycles} cycles")
        if cycles > 3_000:
            self.began, self.sent = None, 0                 # its 30 s are over

    def do_restart(self):
        reason = self.rng.choice((POWERON, POWERON, BROWNOUT, PANIC, TASK_WDT))
        self.restart(reason, f"for reason {reason}")
        self.rig.hello(1)

    selected_in = None      # the run of the board in which an image was selected: it takes no other before its restart

    def do_spoil(self):
        """The flash itself: a selection entry can no longer be read, or the running image no longer loads while the other slot holds a whole
        one of ours, and the board starts anew (gone bad under a running board and an update beside it: core/dfu.h). Not in a trial: the
        old image or its entry gone THEN leaves only the new one, however it does."""
        flash = self.flash
        if self.pending() or flash.facts()["other_selected"] or flash.marginal:
            return
        there = [i for i in range(2) if flash.otadata[i] is not None]
        if self.rng.random() < 0.5 and there:
            i = self.rng.choice(there)
            flash._put(i, None)
            what = f"selection entry {i}"
        else:
            other = flash.slots[1 - flash.running]
            size = F.whole(other)
            if not size or F.identity(other)[1] in self.crashing or not F.verify_raw(F.raw_public(self.key), bytes(other[:size]), bytes(other[size + 4:size + F.SIGNATURE_BLOCK])):
                return
            flash.slots[flash.running][F.BODY_AT + 7] ^= 0xFF
            what = f"a spot of b{flash.facts()['build_number']}"
        self.hit("spoilt")
        was, self.lost_confirm = self.lost_confirm, True
        self.note(f"gone bad: {what}")
        self.restart(POWERON, "to that")
        self.confirmed, self.lost_confirm = self.flash.facts()["build_number"], was
        self.rig.hello(1)

    def do_cut(self):
        self.flash.cut_in = self.rng.choice((1, 2, 5, "begin", "save", "select", "confirm", "finish", "wipe"))

    def do_key(self):
        self.sb.io0_low = not self.sb.io0_low
        self.note(f"the BOOT key {'down' if self.sb.io0_low else 'up'}")

    def do_hand(self):
        sid, on = self.rng.randrange(1, 7), self.rng.random() < 0.4
        if sid in self.unplugged:
            return
        self.sb.bus.servo(sid).poke(40, int(on))
        self.by_hand = True
        self.note(f"servo {sid} {'on' if on else 'off'} by hand")

    unplugged = frozenset()
    plugged_in_us = -10_000_000

    met = perhaps_met = ARM     # servos the board has met since its start: surely, for they were there then; and at most
    n_starts = 0

    def starts(self):
        """Has the board begun anew since the last look? Then it has met who is there now."""
        if len(self.sb.resets) != self.n_starts:
            self.n_starts = len(self.sb.resets)
            self.met = self.perhaps_met = ARM - self.unplugged

    def do_plug(self):
        """One servo's plug, or the arm's 12 V; out, or everything in again. The board lives on its USB cable. The one cable
        carries the supply too: a servo that was out comes back switched off. Or the data line alone (SW1, a broken wire): who is behind it
        says nothing and keeps the torque it has."""
        self.starts()
        out = self.rng.choice((set(), set(), {self.rng.randrange(1, 7)}, set(range(1, 7))))
        line = self.rng.random() < 0.4
        for sid in range(1, 7):
            if sid in out and not line:
                self.sb.bus.servo(sid).poke(40, 0)
            elif sid in out and self.rng.random() < 0.3:
                self.sb.bus.servo(sid).poke(40, 1)               # another program has switched it on
                self.by_hand = True
            self.sb.bus.set_silent(sid, sid in out)
        if self.unplugged and not out:
            self.plugged_in_us = self.sb.clock.now_us
        self.unplugged = frozenset(out)
        self.perhaps_met = self.perhaps_met | ARM - self.unplugged
        self.note(f"{'the data line of' if line else 'unplugged:'} {sorted(out) or 'nothing'}")

    # ── the end ────────────────────────────────────────────────────────────
    def rescued(self):
        """Off and on; an image on trial confirmed or given up; and a new image goes on. Always."""
        rig, self.sb.io0_low, self.flash.cut_in = self.rig, False, None
        for sid in range(1, 7):
            self.sb.bus.servo(sid).poke(40, 0)
            self.sb.bus.set_silent(sid, False)
        self.restart(POWERON, "the teacher's")
        rig.hello(1)
        self.sb.run_cycles(200)
        if self.pending():
            got = rig.confirm(self.flash.facts()["build_number"])
            self.rule(got == ("ok", 0), f"the last confirm: {got}")
            self.confirmed = max(self.confirmed, self.flash.facts()["build_number"])
        build = max([self.confirmed, *self.good, *self.crashing]) + 1
        got = rig.install(self.signed(build), build)
        self.rule(got == ("ok", 0), f"the board takes no update any more: {got}")
        rig.restart()
        self.rule(rig.confirm(build) == ("ok", 0) and rig.running == build, f"b{build} does not run")

    def live(self, steps=STEPS):
        try:
            for _ in range(steps):
                self.step()
            self.rescued()
        finally:
            self.sb.close()
        return self.hits


KEYS = None


def lives(first, count, **kw):
    hits = {}
    for seed in range(first, first + count):
        for name, n in Life(seed, **kw).live().items():
            hits[name] = hits.get(name, 0) + n
    return hits


def setUpModule():
    global KEYS
    KEYS = (F.new_key(), F.new_key())


class Walk(unittest.TestCase):
    def test_random_lives(self):
        hits = lives(SEED, LIVES)
        if LIVES > 200:
            print(f"\n{LIVES} lives from seed {SEED}: " + ", ".join(f"{k} {v}" for k, v in sorted(hits.items())))
        for name in ("BEGIN ok", "BEGIN downgrade", "BEGIN dfu_rejected", "BEGIN dfu_unconfirmed", "BEGIN dfu_state", "DFU_DATA ok",
                     "DFU_DATA dfu_offset", "DFU_DATA dfu_image", "DFU_DATA wrong_variant", "DFU_DATA bad_length", "DFU_END ok",
                     "DFU_END dfu_signature", "DFU_CONFIRM ok", "DFU_CONFIRM dfu_state", "REBOOT ok", "cut in write", "cut in save",
                     "cut in select", "cut in confirm", "cut in begin", "DFU_CONFIRM dfu_unconfirmed", "spoilt",
                     *(("cut in wipe",) if LIVES >= 500 else ())):
            self.assertGreater(hits.get(name, 0), 0, f"no life came to: {name}")


if __name__ == "__main__":
    unittest.main()
