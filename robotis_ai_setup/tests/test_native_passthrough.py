# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The provisioning passthrough: its gate, its rules, and the real provisioning tool behind it (spec B, B10 acceptance 2;
``core/passthrough.h``). On the soft board, whose images carry an authority key the test made in memory.

``Bytes`` sends the board packets of every kind, right, broken and mutated, with the simulated servos' write log as the
judge: whatever a host sends, nothing outside the allowlist reaches a servo. ``Teeth`` plants a fault for every rule.
"""

from __future__ import annotations

import contextlib
import io
import os
import random
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402
from edubotics_boardproto import passthrough_client as pc  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from test_native_dfu import ALL, DfuCase, torqued_board  # noqa: E402
from test_native_provision_leader import JIG_RAW, load_tool  # noqa: E402

OK = ("ok", 0)
DER_OF_A_STRANGER = bytes.fromhex("3044022011223344556677889900aabbccddeeff11223344556677889900aabbccddeeff"
                                  "02200102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f20")
NO_REGISTER = 0xFFFF
ALLOWED = set(spec.PASSTHROUGH_WRITE_REGISTERS)


class PassCase(DfuCase):
    def challenge(self, rig):
        """(the ACK, the PROV_CHALLENGE_ACK that came before it or None)."""
        before = len(rig.h.named("PROV_CHALLENGE_ACK"))
        got = rig.ask("PROV_CHALLENGE")
        told = rig.h.named("PROV_CHALLENGE_ACK")[before:]
        return got, told[-1] if told else None

    def signature(self, rig, told, key=None):
        return F.sign_raw(key or rig.authority, pc.challenge_message(told))

    def unlocked(self, rig):
        rig.silent_for(2)                                            # the gate opens 2 s after a start
        got, told = self.challenge(rig)
        self.assertEqual(got, OK)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), OK)
        self.assertEqual(rig.state, "passthrough")
        return rig

    def packet(self, rig, pkt, replies=1, timeout_ms=20):
        """(the ACK, the servo's reply or None)."""
        before = len(rig.h.named("PASSTHROUGH_REPLY"))
        got = rig.ask("PASSTHROUGH", timeout_ms=timeout_ms, expected_replies=replies, pkt=bytes(pkt))
        told = rig.h.named("PASSTHROUGH_REPLY")[before:]
        return got, bytes(told[-1]["bytes"]) if told else None


class Gate(PassCase):
    def test_refused_without_valid_signature(self):
        rig = self.rig()
        rig.silent_for(2)
        read = pc.packet(1, pc.READ, bytes([56, 2]))
        self.assertEqual(self.packet(rig, read), (("not_unlocked", 0), None))
        self.assertEqual(rig.ask("PASSTHROUGH_END"), ("not_unlocked", 0))
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=bytes(64)), ("challenge_expired", 0), "no challenge was asked for")
        for name, sign in (("a stranger's", lambda told: self.signature(rig, told, rig.stranger)),
                           ("the update key's", lambda told: self.signature(rig, told, rig.key)),
                           ("zeros", lambda told: bytes(64)),
                           ("another board's", lambda told: self.signature(rig, dict(told, mac=b"\2\0\0\0\0\2"))),
                           ("an older challenge's", lambda told: self.signature(rig, dict(told, counter=told["counter"] - 1)))):
            with self.subTest(signature=name):
                got, told = self.challenge(rig)
                self.assertEqual(got, OK)
                self.assertEqual(rig.ask("PROV_UNLOCK", sig=sign(told)), ("bad_signature", 0))
                self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("busy", 0), "locked for 2 s")
                self.assertEqual(self.challenge(rig), (("busy", 0), None))
                rig.silent_for(1.9)
                self.assertEqual(self.challenge(rig)[0], ("busy", 0))
                rig.silent_for(0.2)
                self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("challenge_expired", 0),
                                 "the wrong attempt spent it")
                self.assertEqual(self.packet(rig, read)[0], ("not_unlocked", 0))
        self.assertEqual(rig.state, "limp")

    def test_unlock_from_provision_fault(self):
        """FX-C2: the state every arm that needs provisioning boots into."""
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.servo(3).poke_u16(16, 1000)
        rig = self.rig(bus)
        self.assertEqual(rig.state, "provision_fault")
        self.unlocked(rig)

    def test_a_missing_servo_does_not_block_and_a_torqued_one_does(self):
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.set_silent(3, True)
        self.unlocked(self.rig(bus))

    def test_refused_with_a_torqued_servo(self):
        rig = self.rig()
        rig.silent_for(2)
        self.assertEqual(torqued_board(rig), "ok")
        self.assertEqual(self.challenge(rig), (("not_limp", 0), None))
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=bytes(64)), ("not_limp", 0))
        end = [HOME[0] + 600, *HOME[1:]]
        self.assertEqual(rig.traj([(0, HOME), (500_000, end)]), "ok")
        self.assertEqual(self.challenge(rig), (("not_limp", 0), None), "in a motion it is under power too")
        rig.run_us(1_000_000)
        self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0), OK)
        got, told = self.challenge(rig)
        self.assertEqual(got, OK)
        rig.bus.servo(6).poke_u16(40, 1)                             # by hand, behind the board's back
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("not_limp", 0), "every servo is asked")
        self.assertEqual(rig.state, "limp")
        for lost, on, want in ((1, True, "not_limp"), (2, True, "read"), (1, False, "ok"), (2, False, "read")):
            with self.subTest(answers_lost=lost, torque=on):         # unknown is not off; and one lost answer is asked for again
                rig = self.rig()
                rig.silent_for(2.1)
                _got, told = self.challenge(rig)
                rig.bus.servo(2).poke_u16(40, int(on))
                rig.bus.drop_replies(2, lost, 40)
                good = self.signature(rig, told)
                rig.bus.drop_replies(2, lost, 40)
                self.assertEqual(rig.ask("PROV_UNLOCK", cycles=1, sig=good), (want, 0))
                self.assertEqual(rig.state, "passthrough" if want == "ok" else "limp")
        fresh = fs.v1_arm(present=HOME, gravity=False)                # a swapped servo answers late (Return_Delay as shipped)
        fresh.servo(4).poke(7, 250)
        rig = self.rig(fresh)
        rig.silent_for(2.1)
        rig.bus.servo(4).poke_u16(40, 1)
        self.assertEqual(rig.ask("PROV_UNLOCK", cycles=1, sig=self.signature(rig, self.challenge(rig)[1])), ("not_limp", 0))
        faulty = fs.v1_arm(present=HOME, torque=True, gravity=False)
        faulty.servo(3).poke_u16(16, 1000)
        rig = self.rig(faulty)
        rig.silent_for(2)
        self.assertEqual(rig.state, "provision_fault")
        self.assertEqual(self.challenge(rig), (("not_limp", 0), None))

    def test_a_servo_that_has_not_said_is_no_servo_that_holds(self):
        """It answers the PING, and what it says of its torque is never heard: so it is with two servos that have one id. STATE tells of it as of
        one that may hold, for whoever reads „limp“ takes hold of the arm. The gate is not shut for it: the set-up tool was told „under
        power“ and sent the person round in a circle. And the bus side asks every servo before it opens."""
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.drop_replies(1, 1000, 40)
        rig = self.rig(bus)
        rig.silent_for(2)
        view = rig.view()
        self.assertEqual((rig.state, view["torque_mask"], view["torque_read_mask"]), ("provision_fault", 0, 1))
        got, told = self.challenge(rig)
        self.assertEqual(got, OK, "its counter goes into the flash, whose rule goes by the same word")
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("read", 0), "unknown is not off")

    def test_every_state_has_its_own_word(self):
        """What the person at the set-up reads hangs on it: „under power“ only for an arm that is."""
        lib, said = self.rig().sb.lib, {0: "ok", **{code.value: code.name for code in codes.CODES}}
        words = {name: tuple(said[lib.bp_pass_state_refusal(number, holds)] for holds in (0, 1)) for name, number in G.ENUMS["kernel_state"].items()}
        powered = ("hold", "mixed_torque", "moving", "stopping", "teleop", "setpoint")
        self.assertEqual(words, {
            **dict.fromkeys(powered, ("not_limp", "not_limp")), "limp": ("ok", "not_limp"), "provision_fault": ("ok", "not_limp"),
            "bus_silent": ("read", "read"), "boot_probing": ("not_probed", "not_probed"), "update": ("bad_mode", "bad_mode"),
            "passthrough": ("ok", "ok")})

    def test_challenge_single_use_and_expiry(self):
        rig = self.rig()
        rig.silent_for(2)
        got, told = self.challenge(rig)
        self.assertEqual((got, told["expires_in_ms"], told["counter"]), (OK, 60_000, 1))
        good = self.signature(rig, told)
        rig.silent_for(60)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=good), ("challenge_expired", 0))
        first, second = self.challenge(rig)[1], self.challenge(rig)[1]
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, first)), ("bad_signature", 0), "a new one replaces it")
        rig.silent_for(2.1)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, second)), ("challenge_expired", 0))
        got, told = self.challenge(rig)
        good = self.signature(rig, told)
        rig.hello(host_kind=2)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=good), ("challenge_expired", 0), "a challenge belongs to its session")
        got, told = self.challenge(rig)
        good = self.signature(rig, told)
        rig.silent_for(59)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=good), OK)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=good), ("challenge_expired", 0), "and is good for one unlock")

    def test_a_reset_never_shortens_the_lock_out(self):
        rig = self.rig()
        rig.silent_for(2)
        _got, told = self.challenge(rig)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=bytes(64)), ("bad_signature", 0))
        for reason in (1, 3):
            rig.restart(reason)
            self.assertEqual(self.challenge(rig)[0], ("busy", 0))
            self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("busy", 0))
        rig.silent_for(2)
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), ("challenge_expired", 0), "nor keeps a challenge")

    def test_the_unlock_belongs_to_its_session(self):
        rig = self.unlocked(self.rig())
        read = pc.packet(1, pc.READ, bytes([56, 2]))
        self.assertEqual(self.packet(rig, read)[0], OK)
        rig.hello()
        self.assertEqual(self.packet(rig, read), (("not_unlocked", 0), None))
        self.assertEqual(rig.ask("PASSTHROUGH_END"), ("not_unlocked", 0))
        got, told = self.challenge(rig)
        self.assertEqual(got, OK, "it may ask for its own")
        self.assertEqual(rig.ask("PROV_UNLOCK", sig=self.signature(rig, told)), OK)
        self.assertEqual(self.packet(rig, read)[0], OK)

    def test_the_way_out_is_a_restart(self):
        rig = self.unlocked(self.rig())
        self.assertEqual(rig.do("ENERGISE"), "bad_mode")
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", 0))
        self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0), OK)
        self.assertEqual(rig.state, "passthrough", "a torque-off does not leave it")
        self.assertEqual(rig.ask("PASSTHROUGH_END"), OK)
        self.assertEqual([reason for _t, reason in rig.sb.resets], [3])
        rig.hello()
        self.assertEqual(rig.state, "limp")

    def test_ten_minutes_without_a_frame(self):
        rig = self.unlocked(self.rig(trace=False))
        rig.replayed = False
        rig.heartbeat(50_000)
        read = pc.packet(1, pc.READ, bytes([56, 2]))
        rig.run_us(599_000_000)
        self.assertEqual(self.packet(rig, read)[0], OK, "a frame begins them anew")
        rig.run_us(599_000_000)
        self.assertEqual((rig.state, rig.sb.resets), ("passthrough", []))
        rig.run_us(500_000)
        self.assertEqual(self.challenge(rig)[0], OK, "anybody may ask for a challenge, and it keeps nothing open")
        rig.run_us(1_500_000)
        self.assertEqual([reason for _t, reason in rig.sb.resets], [3], "heartbeats do not count, nor do challenges")

    def test_a_host_that_goes_away_inside_the_unlock(self):
        """The HELLO comes before the unlock's answer: nobody holds the open gate, and it still closes by itself."""
        rig = self.rig(trace=False)
        rig.replayed = False
        rig.silent_for(2)
        _got, told = self.challenge(rig)
        rig.sb.link_full = True                                      # the answer waits on the board
        rig.send("PROV_UNLOCK", sig=self.signature(rig, told))
        rig.cycles(2)
        self.assertEqual(rig.state, "passthrough")
        rig.nonce += 1
        rig.h.hello(nonce=rig.nonce)
        rig.sb.link_full = False
        rig.cycles(1)
        self.assertEqual(self.packet(rig, pc.packet(1, pc.PING))[0], ("not_unlocked", 0))
        rig.silent_for(601)
        self.assertEqual([reason for _t, reason in rig.sb.resets], [3])

    def test_the_monitor_leaves_it_alone(self):
        """FX-B5: the 100 Hz loop stands still while the tool thinks, and a servo may take half a second."""
        rig = self.rig(monitor=True, monitor_resets=True)
        self.unlocked(rig)
        mark = len(rig.states())
        rig.silent_for(5)
        self.assertEqual((rig.sb.monitor_restarts, rig.state), ([], "passthrough"))
        self.assertEqual(len(rig.states()), mark, "no STATE: nothing is read")
        rig.bus.set_silent(4, True)
        for _ in range(4):
            got, reply = self.packet(rig, pc.packet(4, pc.PING), timeout_ms=500)
            self.assertEqual((got, reply), (OK, b""))
        self.assertEqual(rig.sb.monitor_restarts, [])


class Rules(PassCase):
    """FX-C17: what passes."""

    def refused(self, rig, pkt, detail):
        mark, seen = rig.mark(), len(rig.sb.trace)
        got, reply = self.packet(rig, pkt)
        self.assertEqual((got, reply), (("passthrough_forbidden", detail), None))
        self.assertEqual(rig.writes(mark), [])
        self.assertFalse([line for line in rig.sb.trace[seen:] if line.startswith("S ")], "nothing went onto the bus")

    def write(self, sid, addr, data):
        return pc.packet(sid, pc.WRITE, bytes([addr]) + bytes(data))

    def test_torque_enable_one_refused(self):
        rig = self.unlocked(self.rig())
        for value in (1, 128, 255):
            self.refused(rig, self.write(1, 40, [value]), 40)
        self.refused(rig, self.write(1, 36, [80, 0, 0, 0, 1]), 37)   # the span reaches it; 37 is the first refused
        self.assertEqual(self.packet(rig, self.write(1, 40, [0]))[0], OK)

    def test_id_write_refused(self):
        self.refused(self.unlocked(self.rig()), self.write(1, 5, [2]), 5)

    def test_sync_write_refused(self):
        rig = self.unlocked(self.rig())
        self.refused(rig, pc.packet(254, 0x83, bytes([41, 1, 1, 50])), NO_REGISTER)
        for instruction in (0x82, 0x04, 0x05, 0x06, 0x00, 0x0A, 0x83):
            self.refused(rig, pc.packet(1, instruction, bytes([56, 2])), NO_REGISTER)
        for sid in (254, 255):
            self.refused(rig, pc.packet(sid, pc.WRITE, bytes([18, 0])), NO_REGISTER)
            self.refused(rig, pc.packet(sid, pc.PING), NO_REGISTER)

    def test_baud_rate_and_goal_writes_refused(self):
        rig = self.unlocked(self.rig())
        self.refused(rig, self.write(1, 6, [1]), 6)
        for addr in range(41, 48):
            self.refused(rig, self.write(1, addr, [0]), addr)
        self.refused(rig, self.write(1, 48, [0xE8, 3]), 48)

    def test_every_register_one_by_one(self):
        rig = self.unlocked(self.rig())
        for addr in range(256):
            pkt = self.write(2, addr, [0])
            if addr in ALLOWED:
                mark = rig.mark()
                self.assertEqual(self.packet(rig, pkt, replies=0)[0], OK, addr)
                self.assertEqual([(w.sid, w.addr) for w in rig.writes(mark)], [(2, addr)])
            else:
                self.refused(rig, pkt, addr)
        self.refused(rig, self.write(2, 30, [1, 0, 0, 0, 0]), 34)    # 30..33 allowed, 34 not
        self.refused(rig, self.write(2, 255, [0, 0]), 255)

    def test_read_anywhere_and_ping(self):
        rig = self.unlocked(self.rig())
        for addr, n in ((0, 87), (3, 2), (40, 1), (56, 15), (0, 106)):
            got, reply = self.packet(rig, pc.packet(3, pc.READ, bytes([addr, n])))
            self.assertEqual(got, OK)
            self.assertEqual((reply[2], len(reply)), (3, n + 6), "whole, in one frame")
        for n in (0, 107, 255):
            self.refused(rig, pc.packet(3, pc.READ, bytes([0, n])), NO_REGISTER)
        self.assertEqual(self.packet(rig, pc.packet(3, pc.PING))[1][2], 3)
        self.assertEqual(self.packet(rig, pc.packet(9, pc.PING)), (OK, b""), "nobody has id 9")

    def test_a_malformed_packet_is_not_forwarded(self):
        rig = self.unlocked(self.rig())
        good = pc.packet(1, pc.READ, bytes([56, 2]))
        for name, pkt in (("nothing", b""), ("one byte", b"\xff"), ("no checksum", good[:-1]), ("a wrong checksum", good[:-1] + b"\0"),
                          ("a wrong length", good[:3] + b"\x05" + good[4:]),
                          ("a wrong length under a right checksum", good[:3] + b"\x05" + good[4:-1] + bytes([good[-1] - 1])), ("something behind it", good + b"\0"),
                          ("two packets", good + good), ("no header", b"\xff\0" + good[2:]),
                          ("a PING with a parameter", pc.packet(1, pc.PING, b"\1")),
                          ("a WRITE without data", pc.packet(1, pc.WRITE, bytes([18]))),
                          ("a READ with one parameter", pc.packet(1, pc.READ, bytes([18])))):
            with self.subTest(packet=name):
                self.refused(rig, pkt, NO_REGISTER)

    def test_the_bounds_of_the_command(self):
        rig = self.unlocked(self.rig())
        ping = pc.packet(1, pc.PING)
        for timeout_ms, replies in ((0, 1), (501, 1), (0xFFFF, 1), (20, 2), (20, 255)):
            self.assertEqual(rig.ask("PASSTHROUGH", timeout_ms=timeout_ms, expected_replies=replies, pkt=ping), ("out_of_window", 0))

    def test_a_noisy_line(self):
        """Noise before the header is skipped; a reply cut short, with a wrong checksum or a silly length is no reply."""
        rig = self.unlocked(self.rig())
        bus, send = rig.bus, rig.bus.send
        for name, change, want in (("noise before it", lambda b: b"\x12\xff\x07" + b, True),
                                   ("cut short", lambda b: b[:-1], False), ("a wrong checksum", lambda b: b[:-1] + b"\0", False),
                                   ("a length of 1", lambda b: b[:3] + b"\1" + b[4:], False),
                                   ("a length of 255", lambda b: b[:3] + b"\xff" + b[4:] + bytes(300), False)):
            with self.subTest(line=name):
                def noisy(raw, drop_stale=True, change=change):
                    done = send(raw, drop_stale)
                    first = bus._rx[0][0]
                    bus._rx = [(first + 10 * k, byte) for k, byte in enumerate(change(bus.take_replies()))]
                    return done
                bus.send = noisy
                got, reply = self.packet(rig, pc.packet(1, pc.PING))
                del bus.send
                self.assertEqual((got, bool(reply)), (OK, want))
                self.assertEqual(self.packet(rig, pc.packet(1, pc.PING))[1][2], 1, "and the next one is whole again")

    def test_a_packet_sent_twice_goes_out_once(self):
        rig = self.unlocked(self.rig())
        mark = rig.mark()
        for _ in range(3):
            self.assertEqual(rig.ask("PASSTHROUGH", cmd_id=4711, timeout_ms=20, expected_replies=1, pkt=self.write(1, 18, [12])), OK)
        self.assertEqual(len(rig.writes(mark)), 1)

    def test_sixteen_slow_packets_leave_the_watchdog_its_cycle(self):
        """One packet a cycle: the task watchdog wants the bus task back within a second."""
        rig = self.unlocked(self.rig())
        rig.bus.set_silent(4, True)
        for _ in range(16):
            rig.send("PASSTHROUGH", timeout_ms=500, expected_replies=1, pkt=pc.packet(4, pc.PING))
        longest = 0
        for _ in range(16):
            before = rig.now
            rig.sb.tick()
            longest = max(longest, rig.now - before)
        self.assertLess(longest, 600_000)
        self.assertEqual(len(rig.h.named("PASSTHROUGH_REPLY")), 16)


class Bytes(PassCase):
    def test_nothing_outside_the_allowlist_reaches_a_servo(self):
        rng = random.Random(20261224)
        rig = self.unlocked(self.rig())
        kinds = {"passed": 0, "refused": 0}
        good = [pc.packet(1, pc.WRITE, bytes([18, 12])), pc.packet(2, pc.WRITE, bytes([9, 0, 1, 0, 2])),
                pc.packet(3, pc.WRITE, bytes([40, 0])), pc.packet(4, pc.READ, bytes([56, 15])), pc.packet(5, pc.PING)]
        for k in range(6000):
            if k % 3 == 0:
                pkt = bytearray(rng.choice(good))
                for _ in range(rng.randrange(1, 4)):
                    pkt[rng.randrange(len(pkt))] = rng.randrange(256)
                if rng.random() < 0.7:                               # and its checksum made right again
                    pkt[-1] = ~sum(pkt[2:-1]) & 0xFF
            elif k % 3 == 1:
                pkt = pc.packet(rng.choice((1, 2, 3, 6, 253, 254)), rng.choice((1, 2, 3, 3, 3, 4, 5, 0x82, 0x83)),
                                rng.randbytes(rng.randrange(0, 12)))
                if rng.random() < 0.5 and len(pkt) > 7:
                    pkt = pc.packet(pkt[2], 3, bytes([rng.choice(sorted(ALLOWED))]) + bytes(len(pkt) - 7))
            else:
                pkt = rng.randbytes(rng.randrange(0, 251))
            mark = rig.mark()
            got, _reply = self.packet(rig, pkt, replies=rng.randrange(2), timeout_ms=1)
            writes = rig.writes(mark)
            for w in writes:
                span = set(range(w.addr, w.addr + len(w.data)))
                self.assertLessEqual(span, ALLOWED, bytes(pkt).hex())
                if 40 in span:
                    self.assertEqual(w.data[40 - w.addr], 0, bytes(pkt).hex())
            kinds["passed" if got[0] == "ok" else "refused"] += 1
            if got[0] != "ok":
                self.assertEqual((got[0], writes), ("passthrough_forbidden", []))
        self.assertGreater(min(kinds.values()), 300, kinds)
        self.assertEqual([rig.bus.torque(sid) for sid in range(1, 7)], [0] * 6)


class Fuzz(unittest.TestCase):
    """``fuzz_passthrough.c``: both directions under the memory checkers, judged by a rule of its own."""

    def run_fuzz(self, core=None, count=300_000):
        hostbuild.need_compiler(self)
        binary = hostbuild.build_fuzz_passthrough(ALLOWED, core or hostbuild.CORE)
        return hostbuild.run(binary, str(count), os.environ.get("EDUBOTICS_FUZZ_SEED", "20261224"))

    def test_random_packets_and_random_replies(self):
        done = self.run_fuzz(count=int(os.environ.get("EDUBOTICS_FUZZ_INPUTS", "300000")))
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        inputs, sent, writes, replies = (int(word) for word in done.stdout.split()[1::2])
        self.assertGreater(min(sent, writes, replies), inputs // 100, done.stdout)

    def test_it_finds_what_is_planted(self):
        for name, old, new in (
                ("any register", "if (writable(reg) && (reg", "if ((writable(reg) || reg < 64u) && (reg"),
                ("torque on", "(reg != BP_REG_TORQUE_ENABLE || packet[k] == reg40[0])", "(reg40[0] == 0u)"),
                ("the last byte is not looked at", "for (k = 6; k < n - 1u; k++) {", "for (k = 6; k < n - 2u; k++) {"),
                ("to every servo at once", "packet[2] >= BP_FBUS_BROADCAST_ID", "packet[2] > BP_FBUS_BROADCAST_ID"),
                ("any instruction", "    default:\n        return BP_CODE_PASSTHROUGH_FORBIDDEN;\n    }\n    *detail = 0;", "    default:\n        break;\n    }\n    *detail = 0;"),
                ("a reply of any length", "if (buf[3] < 2u || need > cap) return 0;", "if (buf[3] < 2u || need > cap + 200u) return 0;"),
                ("a reply nobody checked", "return bp_fbus_checksum(buf + 2, got - 3u) == buf[got - 1u] ? got : 0u;", "return got;")):
            with self.subTest(fault=name):
                done = self.run_fuzz(hostbuild.core_with([("passthrough.c", old, new)]), 100_000)
                self.assertNotEqual(done.returncode, 0, "the fuzz did not notice")


class Nonce(PassCase):
    def test_no_repeat_over_1000_challenges_and_20_resets(self):
        """The board's own numbers may be anything here: the counter alone keeps two challenges apart, across resets."""
        for name, rng in (("a generator that always says the same", lambda n: bytes(n)), ("a random one", None)):
            with self.subTest(numbers=name):
                rig = self.rig(rng=rng, trace=False)
                rig.replayed = False
                nonces, counters = set(), []
                for _ in range(20):
                    rig.restart(1)
                    rig.silent_for(2)
                    for _ in range(50):
                        got, told = self.challenge(rig)
                        self.assertEqual(got, OK)
                        nonces.add(bytes(told["nonce"]))
                        counters.append(told["counter"])
                self.assertEqual((len(nonces), counters), (1000, list(range(1, 1001))))

    def test_the_counter_is_written_before_the_answer(self):
        rig = self.rig()
        rig.silent_for(2)
        rig.flash.broken.add("save")
        self.assertEqual(self.challenge(rig), (("dfu_flash", 0), None), "no counter on the flash, no challenge")
        rig.flash.broken.clear()
        rig.restart(1)
        rig.silent_for(2)
        self.assertEqual(self.challenge(rig)[1]["counter"], 1)


class TheTool(PassCase):
    """``tools/feetech_provision.provision`` itself, unchanged, through the board and its client."""

    def bus_of(self, rig):
        clock = rig.sb.host_clock()
        client = bc.BoardClient(Transport(rig.sb.serial(READ_TIMEOUT_S), clock), clock=clock,
                                host_kind=G.HOST_KIND_PROVISIONING)
        self.assertEqual(client.connect().code, "ok")
        tool = load_tool("_b10_provision")
        tool.fb = fb = dh.load_bus(rig.bus.clock.time_module())

        def sign(message):
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec
            return rig.authority.sign(message, ec.ECDSA(hashes.SHA256()))
        bus = pc.BoardPassthroughBus(client, sign, bus_error=fb.FeetechBusError, sleep=clock.sleep)
        return tool, bus

    def provision(self, arm, **kw):
        rig = self.rig(arm, trace=False, monitor=True, monitor_resets=True, **kw)
        rig.replayed = False
        self.assertEqual(rig.state, "provision_fault", "an arm that needs it")
        tool, bus = self.bus_of(rig)
        bus.unlock()
        mark = rig.mark()
        with contextlib.redirect_stdout(io.StringIO()):
            record = tool.provision(bus, "V1-TEST", (1,) * 6, tool.apply_arm_spec("v1"))
        writes = rig.writes(mark)
        self.assertTrue(writes)
        for w in writes:
            self.assertLessEqual(set(range(w.addr, w.addr + len(w.data))), ALLOWED)
        self.assertEqual(rig.sb.monitor_restarts, [])
        bus.close()
        rig.hello()
        rig.cycles(3)
        self.assertEqual(rig.state, "limp", "the restarted board accepts its arm")
        return record

    def jigged(self, factory):
        """Six servos in the jig; those of ``factory`` as they ship, the others as the tool left them."""
        bus = fs.SimBus(fs.SimClock(), eeprom_commit_ms=200)
        for index, sid in enumerate(spec.SERVO_IDS):
            bus.add_servo(fs.factory_servo(sid, fs.V1_MODELS[index], raw=JIG_RAW[index]) if sid in factory else
                          fs.provisioned_servo(sid, index, present=2048))
        return bus

    def test_one_servo_swapped_on_an_assembled_kit(self):
        """The one use there is (owner R1). An EEPROM write takes its 200 ms, and no packet runs out of time (FX-D1)."""
        record = self.provision(self.jigged({4}))
        self.assertEqual(len(record["servos"]), 6)

    def test_a_factory_arm(self):
        self.provision(self.jigged(set(spec.SERVO_IDS)))

    def test_the_client_says_what_the_board_refused(self):
        rig = self.rig()
        rig.silent_for(2)
        _tool, bus = self.bus_of(rig)
        with self.assertRaises(pc.PassthroughError) as ctx:
            bus.read(1, 56, 2)
        self.assertEqual(ctx.exception.code, "not_unlocked")
        bus.unlock()
        with self.assertRaises(pc.PassthroughError) as ctx:
            bus.write(1, 5, b"\2")
        self.assertEqual((ctx.exception.code, ctx.exception.detail), ("passthrough_forbidden", 5))
        self.assertFalse(bus.ping(9))
        self.assertTrue(bus.ping(1))
        self.assertEqual(set(bus.sync_read(56, 6, [1, 2, 3, 9])), {1, 2, 3})
        rig.sb.answer_late("PASSTHROUGH", 650_000)                   # past its deadline: the same command again, done once
        mark = rig.mark()
        self.assertEqual(bus.write(1, 18, b"\x0c"), 0)
        self.assertEqual(len(rig.writes(mark)), 1)

    def test_a_strangers_signature_opens_nothing(self):
        rig = self.rig()
        _tool, bus = self.bus_of(rig)                                # asks again until the board's first 2 s are over
        bus._sign = lambda message: DER_OF_A_STRANGER
        with self.assertRaises(pc.PassthroughError) as ctx:
            bus.unlock()
        self.assertEqual(ctx.exception.code, "bad_signature")
        self.assertEqual(rig.state, "limp")


FAULTS = {
    "any signature": ([("passthrough.c", "if (!p->dfu->hal->authority_signed(b->hal->ctx, p->message, sizeof p->message, m->sig)) {", "if (m == NULL) {")],
                      Gate, "test_refused_without_valid_signature"),
    "a challenge lives on after an attempt": ([("passthrough.c", "    p->live = 0; /* one attempt, right or wrong */\n", "")], Gate,
                                              "test_challenge_single_use_and_expiry"),
    "a challenge never ends": ([("passthrough.c", " || now_us(p) - p->issued_us >= BP_PASS_CHALLENGE_TTL_US)", ")")], Gate,
                               "test_challenge_single_use_and_expiry"),
    "a challenge crosses sessions": ([("passthrough.c", "p->challenge_session != bp_board_link_session(b) || ", "")], Gate,
                                     "test_challenge_single_use_and_expiry"),
    "no lock-out": ([("passthrough.c", "        p->locked_until_us = now_us(p) + BP_PASS_LOCKOUT_US;\n", "")], Gate,
                    "test_refused_without_valid_signature"),
    "a reset ends the lock-out": ([("passthrough.c", "    p->locked_until_us = BP_PASS_LOCKOUT_US; /* board time begins at 0 with every start */\n", "")],
                                  Gate, "test_a_reset_never_shortens_the_lock_out"),
    "a held arm may be unlocked": ([("passthrough.c", "    case BP_KERNEL_STATE_HOLD: return BP_CODE_NOT_LIMP;\n", "    case BP_KERNEL_STATE_HOLD: return BP_RESULT_OK;\n")],
                                   Gate, "test_refused_with_a_torqued_servo"),
    "the belief about the torque": ([('kernel.c', '    if (bp_probe_torqued(k->hal, k->board->probe.seen_ids, &silent)) return BP_CODE_NOT_LIMP;\n',
         '    silent = 0;\n')], Gate,
        "test_refused_with_a_torqued_servo"),
    "a torqued fault may be unlocked": ([("passthrough.c", "return holds ? BP_CODE_NOT_LIMP : BP_RESULT_OK;", "(void)holds;\n        return BP_RESULT_OK;")],
                                        Gate, "test_refused_with_a_torqued_servo"),
    "a silent servo shuts the gate": ([("kernel.c", "k->torque_mask | (k->torque_read_mask & ~k->unsaid)", "k->torque_mask | k->torque_read_mask")], Gate,
                                      "test_a_servo_that_has_not_said_is_no_servo_that_holds"),
    "a silent servo shuts the flash": ([("board.c", "*holds = b->hooks->holds(b->hooks->ctx) != 0;", "*holds = told != 0u;")], Gate,
                                       "test_a_servo_that_has_not_said_is_no_servo_that_holds"),
    "a silent arm is under power": ([("passthrough.c", "    case BP_KERNEL_STATE_BUS_SILENT: return BP_CODE_READ;\n", "")], Gate,
                                    "test_every_state_has_its_own_word"),
    "only from LIMP": ([("passthrough.c", "    case BP_KERNEL_STATE_LIMP:\n    case BP_KERNEL_STATE_PROVISION_FAULT:", "    case BP_KERNEL_STATE_LIMP:")],
                       Gate, "test_unlock_from_provision_fault"),
    "the unlock is everybody's": ([("passthrough.c", "return p->open && p->session == bp_board_link_session(p->dfu->board);", "return p->open;")],
                                  Gate, "test_the_unlock_belongs_to_its_session"),
    "the open gate forgets nobody": ([("passthrough.c", "return state == BP_KERNEL_STATE_PASSTHROUGH && now_us(p)", "return p->open && state != 255u && now_us(p)")],
                                     Gate, "test_a_host_that_goes_away_inside_the_unlock"),
    "no ten minutes": ([("passthrough.h", "#define BP_PASS_SILENCE_US 600000000", "#define BP_PASS_SILENCE_US 2000000000")], Gate,
                       "test_ten_minutes_without_a_frame"),
    "TORQUE_OFF leaves the passthrough": ([("kernel.c", "        k->state == S_UPDATE || k->state == S_PASSTHROUGH)\n        return;", "        k->state == S_UPDATE)\n        return;")],
                                          Gate, "test_the_way_out_is_a_restart"),
    "register 40 takes 1": ([("passthrough.c", "if (writable(reg) && (reg != BP_REG_TORQUE_ENABLE || packet[k] == reg40[0])) continue;", "(void)reg40;\n            if (writable(reg)) continue;")],
                            Rules, "test_torque_enable_one_refused"),
    "only the first register is judged": ([("passthrough.c", "        for (k = 6; k < n - 1u; k++) {", "        for (k = 6; k < 7u; k++) {")], Rules,
                                          "test_every_register_one_by_one"),
    "the broadcast id": ([("passthrough.c", "packet[2] >= BP_FBUS_BROADCAST_ID ||", "packet[2] > BP_FBUS_BROADCAST_ID ||")], Rules, "test_sync_write_refused"),
    "any instruction": ([("passthrough.c", "    default:\n        return BP_CODE_PASSTHROUGH_FORBIDDEN;", "    default:\n        break;")], Rules, "test_sync_write_refused"),
    "the length byte is believed": ([("passthrough.c", "        packet[3] != n - 4u || ", "        ")], Rules, "test_a_malformed_packet_is_not_forwarded"),
    "the checksum is not looked at": ([("passthrough.c", "bp_fbus_checksum(packet + 2, n - 3u) != packet[n - 1u])", "0)")], Rules,
                                      "test_a_malformed_packet_is_not_forwarded"),
    "a READ of any length": ([("passthrough.c", " || packet[6] == 0u || packet[6] > BP_PASS_READ_MAX) return", ") return")], Rules, "test_read_anywhere_and_ping"),
    "a wait of any length": ([("passthrough.c", "if (m->timeout_ms == 0u || m->timeout_ms > BP_PASS_TIMEOUT_MS_MAX || ", "if (")], Rules,
                             "test_the_bounds_of_the_command"),
    "sixteen packets a cycle": ([("kernel.c", "            if (c->msg.type == BP_TYPE_PASSTHROUGH) left = 0;\n", "")], Rules,
                                "test_sixteen_slow_packets_leave_the_watchdog_its_cycle"),
    "the refused packet goes out": ([("passthrough.c", "    if (refusal != BP_RESULT_OK) return refusal;\n    memset(reply, 0, sizeof *reply);", "    (void)refusal;\n    memset(reply, 0, sizeof *reply);")],
                                    Bytes, "test_nothing_outside_the_allowlist_reaches_a_servo"),
    "the nonce is the generator's alone": ([("passthrough.c", "        p->message[NONCE - 4u + k] ^= p->message[COUNTER_AT + k];\n", "")], Nonce,
                                           "test_no_repeat_over_1000_challenges_and_20_resets"),
    "the counter is kept in memory": ([("passthrough.c", "    if (!p->dfu->hal->save(ctx, &p->dfu->record)) return BP_CODE_DFU_FLASH;\n", "    (void)ctx;\n")],
                                      Nonce, "test_no_repeat_over_1000_challenges_and_20_resets"),
    "a servo that says nothing counts as off": ([('kernel.c', '    if (silent) return BP_CODE_READ;\n', '')], Gate,
        "test_refused_with_a_torqued_servo"),
    "a servo is asked once": ([('probe.c', '        if (torque < 0) torque = read_register(hal, id, BP_REG_TORQUE_ENABLE, BP_REG_TORQUE_ENABLE_SIZE);\n', '')], Gate,
        "test_refused_with_a_torqued_servo"),
    "a challenge keeps an open gate open": ([('passthrough.c', '    p->issued_us = now_us(p);\n',
         '    p->issued_us = p->frame_us = now_us(p);\n')], Gate,
        "test_ten_minutes_without_a_frame"),
    "a late answer is none": ([('probe.c', now + 'torque = read_register(hal, id, BP_REG_TORQUE_ENABLE, BP_REG_TORQUE_ENABLE_SIZE);',
         now + '{ bp_bus_reply_t r; torque = bp_bus_read(hal, id, BP_REG_TORQUE_ENABLE, 1, BP_BUS_REPLY_WINDOW_US(1), &r) == 0 ? r.data[0] : -1; }')
                             for now in ('        if (!(ids & bit)) continue;\n        ', '        if (torque < 0) ')], Gate,
        "test_refused_with_a_torqued_servo"),
}


class Teeth(unittest.TestCase):
    def test_each_planted_fault_turns_its_test_red(self):
        hostbuild.need_compiler(self)
        for name, (edits, case, method) in FAULTS.items():
            with self.subTest(fault=name):
                core = hostbuild.core_with(edits)
                hostbuild.build_kernel_lib(1, core=core)             # one that does not compile is no fault that a test saw
                broken = type(case.__name__, (case,), {"CORE": core})
                result = unittest.TestResult()
                broken(method).run(result)
                self.assertTrue(result.failures or result.errors, f"{case.__name__}::{method} does not see it")


if __name__ == "__main__":
    unittest.main()
