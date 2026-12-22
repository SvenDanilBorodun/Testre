# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The provisioning tool's leader role, its final read-back and its two loose-servo subcommands (spec B, B11,
the half that needs no board and no key), on the bus simulator (B06), whose servos ship as the vendor's table
says: ``Max_Torque_Limit`` 1000, so a leader write that is missing cannot hide behind a zero.

The follower's byte stream is held to the one the tool sent before B11 (commit 93ecc588), recorded into
``fixtures/provision_follower_stream.json`` by ``record_streams`` with that commit's tool.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_armlink import leader as arm_leader  # noqa: E402
from edubotics_armlink import leader_bus  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

TOOL = reference_paths.abspath(reference_paths.PROVISION_TOOL)
STREAMS = os.path.join(_TESTS, "fixtures", "provision_follower_stream.json")
# The raw ticks of a freshly assembled arm standing at the URDF zero (any tick but the seam's 0).
JIG_RAW = (1500, 3100, 700, 2600, 3900, 23)
FOLLOWER = (1, 2, 3, 4, 5, 6)
LEADER = (11, 12, 13, 14, 15, 16)
LEADER_DV = 60          # the leader's own 6 V supply
FOLLOWER_DV = 120       # the follower's 12 V supply
STS3215, STS3250 = arm_spec.STS3215_MODEL_NUMBER, arm_spec.STS3250_MODEL_NUMBER
CLOSING_DE = ("[OK] Leader-Arm provisioniert. Bitte das Netzteil des Leader-Arms einmal aus- und wieder einschalten, "
              "damit die Drehmomentgrenze 0 auch im Arbeitsspeicher gilt.")
FOLLOWER_CLOSING_DE = "[OK] Provisionierung abgeschlossen — Arm ist dauerhaft kalibriert."


def load_tool(name="_b11_provision", path=TOOL):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


def arm(clock, ids, *, dv, models=fs.V1_MODELS):
    """Six factory servos with ``ids``, jigged, on ``dv`` tenths of a volt."""
    sim = fs.SimBus(clock, arm_ids=tuple(ids))
    for i, sid in enumerate(ids):
        servo = fs.factory_servo(sid, models[i], raw=JIG_RAW[i])
        servo.voltage_dv = dv
        sim.add_servo(servo)
    return sim


def follower(clock=None):
    return arm(clock or fs.SimClock(), FOLLOWER, dv=FOLLOWER_DV)


def leader(clock=None, *, dv=LEADER_DV, models=(STS3215,) * 6):
    return arm(clock or fs.SimClock(), LEADER, dv=dv, models=models)


def quirks(sim, ids):
    """The vendor quirks the tool repairs: a mute Response_Status_Level, multi-turn feedback, a rescaled angle
    map and a legacy Homing_Offset with the jig at the encoder's seam."""
    sim.servo(ids[1]).poke(8, 0)
    sim.servo(ids[2]).poke(18, 0x10)
    sim.servo(ids[4]).poke(30, 2)
    sim.servo(ids[5]).poke_u16(31, 85)
    return sim


@contextlib.contextmanager
def on_sim(tool, sim):
    """``tool.fb`` = the bus module on the simulator's clock; yields a bus of it over ``sim``, opened the way
    the tool opens one."""
    fb = dh.load_bus(sim.clock.time_module())
    with mock.patch.object(tool, "fb", fb):
        yield fb.FeetechBus("sim", timeout_s=0.2, serial_factory=sim.serial_factory())


def provision(tool, sim, *, role=None, serial="V1-SIM", dry_run=False):
    """``tool.provision`` over ``sim``; ``(record, printed output)``."""
    out = io.StringIO()
    with on_sim(tool, sim) as bus, contextlib.redirect_stdout(out):
        spec = tool.apply_arm_spec("v1")
        kwargs = {} if role is None else {"role": role}
        record = tool.provision(bus, serial, (1,) * 6, spec, dry_run=dry_run, **kwargs)
    return record, out.getvalue()


def refusal(case, tool, sim, **kwargs):
    """The leader provision of ``sim`` ends in SystemExit with nothing written; its sentence."""
    with case.assertRaises(SystemExit) as ctx:
        provision(tool, sim, role="leader", **kwargs)
    case.assertEqual(sim.write_log, [], "no write before a refusal")
    return str(ctx.exception)


def writes(sim):
    return [(w.sid, w.addr, w.data.hex()) for w in sim.write_log]


def writes_to(sim, register):
    """[(servo, the byte that lands in ``register``)] of every write that reaches it."""
    return [(w.sid, w.data[register - w.addr]) for w in sim.write_log if w.addr <= register < w.addr + len(w.data)]


def record_streams(tool):
    """Every host packet of two follower provisions of one jigged, quirky arm: from the factory, and again."""
    sim = quirks(follower(), FOLLOWER)
    provision(tool, sim)
    first = [p.raw.hex() for p in sim.packets]
    sim.brown_out()
    del sim.packets[:]
    provision(tool, sim)
    return {"factory": first, "again": [p.raw.hex() for p in sim.packets]}


class InReadBack(fs.Rule):
    """``reading`` is true from the read-back's first packet on: every servo re-locked, the last jig re-read done."""

    def __init__(self):
        self.locked, self.jig_reads, self.reading = set(), 0, False

    def on_applied(self, sim, servo, addr, data, pkt):
        if addr == 55 and data == b"\x01":
            self.locked.add(servo.id)

    def on_packet(self, sim, pkt):
        if len(self.locked) == 6 and not self.reading:
            if self.jig_reads == 6:
                self.reading = True
            elif pkt.reads_register(56):
                self.jig_reads += 1
        return False


class Changed(InReadBack):
    """A write that did not hold: servo ``sid``'s register changes just before the tool reads it back."""

    def __init__(self, sid, addr, value, size=1):
        super().__init__()
        self.sid, self.addr, self.value, self.size, self.done = sid, addr, value, size, False

    def on_packet(self, sim, pkt):
        super().on_packet(sim, pkt)
        if self.reading and not self.done:
            self.done = True
            servo = sim.servo(self.sid)
            servo.poke(self.addr, self.value(servo) if callable(self.value) else self.value, self.size)
        return False


class Unanswered(InReadBack):
    """``count`` replies of the read-back (of servo ``sid``, when given) are lost, garbled or never asked for."""

    def __init__(self, kind, count=1, sid=None):
        super().__init__()
        self.kind, self.left, self.sid = kind, count, sid

    def _take(self, sid):
        if not self.reading or not self.left or self.sid not in (None, sid):
            return False
        self.left -= 1
        return True

    def on_packet(self, sim, pkt):
        super().on_packet(sim, pkt)
        return self.kind == "lost" and self._take(pkt.id)

    def on_reply(self, sim, servo, pkt):
        return self.kind if self.kind != "lost" and self._take(servo.id) else None


class At(fs.Rule):
    """The ``n``-th host packet from now meets ``kind``: lost on the line, its reply dropped or garbled, or the
    supply gone for a moment just before the servos hear it (``dip``: nothing is lost on the wire)."""

    def __init__(self, n, kind):
        self.n, self.kind, self.i = n, kind, -1

    def on_packet(self, sim, pkt):
        self.i += 1
        if self.i == self.n and self.kind == "dip":
            sim.brown_out()
        return self.i == self.n and self.kind == "lost"

    def on_reply(self, sim, servo, pkt):
        return self.kind if self.i == self.n and self.kind in ("drop", "corrupt") else None


class DipBefore(fs.Rule):
    """The supply gone for a moment just before the first WRITE to ``addr`` of servo ``sid`` arrives."""

    def __init__(self, sid, addr):
        self.sid, self.addr, self.done = sid, addr, False

    def on_packet(self, sim, pkt):
        if not self.done and pkt.instr == fs.WRITE and pkt.id == self.sid and pkt.params[0] == self.addr:
            self.done = True
            sim.brown_out()
        return False


def eeprom(sim):
    return [bytes(servo.eeprom) for servo in sim.servos]


class TheFollowerIsUnchanged(unittest.TestCase):
    """Spec B11 acceptance 1: the follower/adapter stream is today's plus only READs after the re-lock."""

    def test_the_stream_is_the_recorded_one_plus_reads_after_the_relock(self):
        with open(STREAMS, encoding="utf-8") as fh:
            before = json.load(fh)
        after = record_streams(load_tool())
        for name in ("factory", "again"):
            with self.subTest(run=name):
                old, new = before[name], after[name]
                self.assertGreater(len(old), 100)
                self.assertEqual(new[:len(old)], old, "the stream up to today's last packet changed")
                added = [bytes.fromhex(p)[4] for p in new[len(old):]]
                self.assertTrue(added, "no read-back after the re-lock")
                self.assertEqual(set(added), {0x02}, "only READs may follow")

    def test_the_default_role_is_the_follower(self):
        tool = load_tool()
        default, explicit = quirks(follower(), FOLLOWER), quirks(follower(), FOLLOWER)
        a, _ = provision(tool, default)
        b, _ = provision(tool, explicit, role="follower")
        self.assertEqual([p.raw for p in default.packets], [p.raw for p in explicit.packets])
        self.assertEqual((a["role"], b["role"]), ("follower", "follower"))
        self.assertNotIn("leader_design", a)
        self.assertEqual([e["max_torque"] for e in a["servos"]], [800] * 5 + [150])


class LeaderRole(unittest.TestCase):
    """Spec B11 acceptance 2–4 and the O4 leader's voltage refusal."""

    def setUp(self):
        self.tool = load_tool()

    def test_leader_is_provisioned_limp_with_ids_11_to_16(self):
        sim = leader()
        self.assertEqual([sim.servo(sid).peek(16, 2) for sid in LEADER], [1000] * 6, "the factory value")
        record, out = provision(self.tool, sim, role="leader")
        reg16 = [(w.sid, w.addr, w.data) for w in sim.write_log if w.addr <= 17 and w.addr + len(w.data) > 16]
        self.assertEqual(reg16, [(sid, 16, b"\x00\x00") for sid in LEADER])
        self.assertEqual(sorted({w.sid for w in sim.write_log}), list(LEADER))
        self.assertEqual(writes_to(sim, 40), [], "a factory servo reads Torque_Enable 0: nothing to write")
        self.assertEqual(writes_to(sim, 48) + writes_to(sim, 49), [], "RAM Torque_Limit is never written")
        back = {row["id"]: row for row in record["safety_readback"]}
        self.assertEqual(sorted(back), list(LEADER))
        for sid in LEADER:
            with self.subTest(servo=sid):
                self.assertEqual(back[sid]["max_torque_limit"], 0)
                self.assertEqual((back[sid]["return_delay"], back[sid]["response_status_level"], back[sid]["lock"],
                                  back[sid]["operating_mode"], back[sid]["torque_enable"]), (0, 1, 1, 0, 0))
                self.assertFalse(back[sid]["phase"] & 0x10)
        self.assertEqual(record["role"], "leader")
        self.assertEqual(record["leader_design"], "a")
        self.assertEqual(record["profile_id"], "v1_studio")
        self.assertEqual([e["max_torque"] for e in record["servos"]], [0] * 6)
        self.assertEqual([e["id"] for e in record["servos"]], list(LEADER))
        self.assertIn("torque=0", out)
        # Persisted: a power cycle keeps 16 = 0 and copies it into the RAM Torque_Limit.
        sim.brown_out()
        self.assertEqual([(sim.servo(s).peek(16, 2), sim.servo(s).peek(48, 2)) for s in LEADER], [(0, 0)] * 6)

    def test_a_torqued_leader_servo_is_switched_off_and_nothing_else_is_written_to_register_40(self):
        sim = leader()
        for sid in LEADER:
            sim.servo(sid).poke(40, 1)
        provision(self.tool, sim, role="leader")
        self.assertEqual(writes_to(sim, 40), [(sid, 0) for sid in LEADER])

    def test_a_second_run_writes_nothing_to_register_16(self):
        sim = leader()
        provision(self.tool, sim, role="leader")
        sim.brown_out()
        del sim.write_log[:]
        record, _out = provision(self.tool, sim, role="leader")
        self.assertEqual(writes_to(sim, 16) + writes_to(sim, 17), [])
        self.assertEqual([row["max_torque_limit"] for row in record["safety_readback"]], [0] * 6)

    def test_leader_stream_differs_from_the_follower_only_in_ids_and_register_16(self):
        fol, lead = quirks(follower(), FOLLOWER), quirks(leader(), LEADER)
        provision(self.tool, fol)
        provision(self.tool, lead, role="leader")
        mine = [(sid - 10, addr, data) for sid, addr, data in writes(lead)]
        theirs = writes(fol)
        self.assertEqual(len(mine), len(theirs))
        self.assertGreater(len(theirs), 40)
        for a, b in zip(mine, theirs):
            if b[1] == 16:
                self.assertEqual(a[:2], b[:2])
                self.assertEqual((a[2], b[2]), ("0000", "9600" if b[0] == 6 else "2003"))
            else:
                self.assertEqual(a, b)

    def test_max_torque_is_a_literal_not_an_option(self):
        with open(TOOL, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        assigned = [n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                    and any(isinstance(t, ast.Name) and t.id == "LEADER_MAX_TORQUE"
                            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
        self.assertEqual(len(assigned), 1)
        self.assertIn(assigned[0], tree.body, "a module-level literal")
        self.assertIsInstance(assigned[0].value, ast.Constant)
        self.assertEqual((type(assigned[0].value.value), assigned[0].value.value), (int, arm_spec.LEADER_MAX_TORQUE))
        self.assertEqual(arm_spec.LEADER_MAX_TORQUE, 0)
        self.assertFalse(any(isinstance(n, ast.Global) and "LEADER_MAX_TORQUE" in n.names for n in ast.walk(tree)))
        options = [a.value for n in ast.walk(tree)
                   if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "add_argument"
                   for a in list(n.args) + [k.value for k in n.keywords if k.arg == "dest"]
                   if isinstance(a, ast.Constant)]
        self.assertGreater(len(options), 5)
        self.assertEqual([o for o in options if "torque" in str(o).lower()], [])

    def test_role_and_design_stay_outside_the_checksum(self):
        sim = leader()
        record, _out = provision(self.tool, sim, role="leader")
        self.assertEqual(record["checksum"], self.tool.record_checksum(record["servos"], "V1-SIM", (1,) * 6))
        fol, _out = provision(self.tool, follower())
        self.assertNotEqual(record["checksum"], fol["checksum"], "max_torque differs, and it is inside")

    def test_leader_refused_on_a_12_volt_bus_before_any_write(self):
        # A mute servo among them: its level repair is a write, so the voltage check must come first.
        sim = quirks(leader(dv=FOLLOWER_DV), LEADER)
        message = refusal(self, self.tool, sim)
        self.assertIn("12,0 V", message)
        self.assertIn("12-V-Netzteil des Follower-Arms", message)

    def test_the_o4_leader_literals(self):
        self.assertEqual(arm_spec.LEADER_ACCEPTED_MODELS, (STS3215,))
        self.assertEqual(arm_spec.LEADER_VOLTAGE_RANGE_DV, (50, 84))

    def test_the_simulators_leader_is_one_the_tool_accepts(self):
        record, _out = provision(self.tool, fs.leader_arm(), role="leader", dry_run=True)
        self.assertEqual(record["role"], "leader")


class TheArmLinkAcceptsIt(unittest.TestCase):
    """A leader the tool provisioned, judged by the arm link's own fingerprint (appendix protocol §6.5): the
    reader the leader is set up for."""

    def test_only_after_the_power_cycle_the_closing_line_asks_for(self):
        sim = quirks(leader(), LEADER)
        provision(load_tool(), sim, role="leader")

        def verdict():
            clock = types.SimpleNamespace(monotonic_ns=lambda: sim.clock.now_us * 1000,
                                          sleep=lambda s: sim.clock.advance(int(s * 1e6)))
            return arm_leader.fingerprint(leader_bus.LeaderBus(Transport(sim.serial(timeout=0.01), clock),
                                                               clock=clock))

        before = verdict()
        self.assertEqual((before.code, before.fp_code), ("leader_fingerprint", "torque_limit_ram"))
        sim.brown_out()
        self.assertEqual(verdict(), arm_leader.OK)


class RoleRefusals(unittest.TestCase):
    """Spec B11 acceptance 5 and the O4 leader: refused before any write."""

    def setUp(self):
        self.tool = load_tool()

    def refused(self, sim, **kwargs):
        return refusal(self, self.tool, sim, **kwargs)

    def test_leader_role_refuses_a_follower(self):
        message = self.refused(follower())
        self.assertIn("Follower", message)
        self.assertIn("[1, 2, 3, 4, 5, 6]", message)

    def test_a_new_leader_servo_still_on_id_1_is_named_too(self):
        sim = leader()
        sim.servo(16).poke(5, 1)
        message = self.refused(sim)
        self.assertIn("[1]", message)
        self.assertIn("assign-id", message)

    def test_only_a_12_volt_reading_blames_the_12_volt_supply(self):
        for dv, blamed in ((90, False), (99, False), (100, True), (120, True)):
            with self.subTest(dv=dv):
                message = self.refused(leader(dv=dv))
                self.assertEqual("12-V-Netzteil" in message, blamed, message)
                self.assertIn("Netzteil des Leader-Arms", message)

    def test_one_follower_servo_beside_the_leader_is_refused(self):
        sim = leader()
        sim.add_servo(fs.extra_device(3))
        self.assertIn("[3]", self.refused(sim))

    def test_every_servos_voltage_is_checked_at_the_range_ends(self):
        for dv, accepted in ((49, False), (50, True), (84, True), (85, False)):
            with self.subTest(dv=dv):
                sim = leader()
                sim.servo(14).voltage_dv = dv
                if accepted:
                    provision(self.tool, sim, role="leader")
                else:
                    message = self.refused(sim)
                    self.assertIn("Servo 14", message)
                    self.assertIn(f"{dv / 10:.1f} V".replace(".", ","), message)

    def test_a_model_the_leader_does_not_take_is_refused(self):
        for models, sid, model in (((STS3215, STS3250) + (STS3215,) * 4, 12, STS3250),
                                   ((STS3215,) * 5 + (1234,), 16, 1234)):
            with self.subTest(model=model):
                message = self.refused(leader(models=models))
                self.assertIn(f"Servo {sid}", message)
                self.assertIn(str(model), message)

    def test_a_silent_leader_servo_names_the_leaders_supply(self):
        sim = leader()
        sim.set_silent(13)
        message = self.refused(sim)
        self.assertIn("Servo 13", message)
        self.assertNotIn("12-V", message)

    def test_a_refusal_holds_on_a_dry_run(self):
        self.refused(leader(dv=FOLLOWER_DV), dry_run=True)


class ReadBack(unittest.TestCase):
    """Every provisioned register read once more after the re-lock (spec B11, ``safety_readback``)."""

    def setUp(self):
        self.tool = load_tool()

    def test_the_record_carries_what_the_servos_read(self):
        record, _out = provision(self.tool, follower())
        claw = record["safety_readback"][-1]
        self.assertEqual(claw, {
            "id": 6, "response_status_level": 1, "return_delay": 0, "min_position_limit": 2048,
            "max_position_limit": 3072, "max_torque_limit": 150, "phase": 0, "protection_current": 310,
            "angular_resolution": 1, "homing_offset": 23 - 2048, "operating_mode": 0, "overload_torque": 80,
            "torque_enable": 0, "lock": 1})

    def test_a_register_that_did_not_hold_stops_the_run(self):
        # (register, the value it falls back to, bytes, record key)
        cases = [(16, 1000, 2, "max_torque_limit"), (28, 400, 2, "protection_current"),
                 (36, 70, 1, "overload_torque"), (33, 1, 1, "operating_mode"), (7, 250, 1, "return_delay"),
                 (8, 0, 1, "response_status_level"), (9, 0, 2, "min_position_limit"),
                 (11, 4095, 2, "max_position_limit"), (30, 2, 1, "angular_resolution"),
                 (31, lambda s: fs.sign_magnitude(s.offset() + 1, 11), 2, "homing_offset"),
                 (18, 0x10, 1, "phase"), (40, 1, 1, "torque_enable"), (55, 0, 1, "lock")]
        for role, ids, build in (("follower", FOLLOWER, follower), ("leader", LEADER, leader)):
            for addr, value, size, key in cases:
                sid = ids[3]
                with self.subTest(role=role, register=key):
                    sim = build()
                    sim.add_rule(Changed(sid, addr, value, size))
                    with self.assertRaises(SystemExit) as ctx:
                        provision(self.tool, sim, role=role)
                    message = str(ctx.exception)
                    self.assertIn("Abschluss-Kontrolle", message)
                    self.assertIn(f"Servo {sid}", message)
                    self.assertIn(key, message)

    def test_a_value_that_did_not_hold_keeps_the_arm_in_the_jig(self):
        sim = follower()
        sim.add_rule(Changed(3, 16, 1000, 2))
        with self.assertRaises(SystemExit) as ctx:
            provision(self.tool, sim)
        self.assertIn("im Jig belassen", str(ctx.exception))

    def test_one_or_two_lost_or_garbled_replies_are_read_again(self):
        clean, _out = provision(self.tool, quirks(follower(), FOLLOWER))
        clean.pop("provisioned_at")
        for kind in ("lost", "drop", "corrupt"):
            for count in (1, 2):
                with self.subTest(kind=kind, count=count):
                    sim = quirks(follower(), FOLLOWER)
                    sim.add_rule(Unanswered(kind, count))
                    record, _out = provision(self.tool, sim)
                    record.pop("provisioned_at")
                    self.assertEqual(record, clean)

    def test_a_servo_that_stops_answering_ends_in_german_and_keeps_the_arm_in_the_jig(self):
        for kind in ("lost", "drop", "corrupt"):
            with self.subTest(kind=kind):
                sim = follower()
                sim.add_rule(Unanswered(kind, count=3, sid=4))
                with self.assertRaises(SystemExit) as ctx:
                    provision(self.tool, sim)
                message = str(ctx.exception)
                self.assertIn("Servo 4 antwortet nicht", message)
                self.assertIn("im Jig belassen", message)

    def test_a_supply_dip_after_the_unlock_stops_before_a_record(self):
        sim = follower()
        sim.add_rule(DipBefore(6, 16))          # the claw's pinch floor would live in RAM only
        with self.assertRaises(SystemExit) as ctx:
            provision(self.tool, sim)
        message = str(ctx.exception)
        for words in ("Servo 6", "Versorgung", "Netzteil", "im Jig belassen"):
            self.assertIn(words, message)

    def test_no_supply_dip_anywhere_ends_in_a_record_the_servos_do_not_hold(self):
        for role, ids, build in (("follower", FOLLOWER, follower), ("leader", LEADER, leader)):
            clean = quirks(build(), ids)
            provision(self.tool, clean, role=role)
            want = eeprom(clean)
            for n in range(len(clean.packets)):
                sim = quirks(build(), ids)
                sim.add_rule(At(n, "dip"))
                try:
                    provision(self.tool, sim, role=role)
                except SystemExit as stopped:
                    self.assertIn("[FEHLER]", str(stopped), (role, n))
                    continue
                sim.brown_out()
                self.assertEqual(eeprom(sim), want, (role, n))

    def test_a_dry_run_reads_nothing_back(self):
        record, _out = provision(self.tool, leader(), role="leader", dry_run=True)
        self.assertNotIn("safety_readback", record)


class AssignId(unittest.TestCase):
    """``assign-id --from N --to M``: one servo alone on the adapter gets its id (before assembly)."""

    def setUp(self):
        self.tool = load_tool()

    def loose(self, *servos):
        sim = fs.SimBus(fs.SimClock())
        for sid, raw in servos:
            servo = fs.factory_servo(sid, STS3215, raw=raw)
            servo.voltage_dv = LEADER_DV
            sim.add_servo(servo)
        return sim

    def assign(self, sim, old, new):
        out = io.StringIO()
        with on_sim(self.tool, sim) as bus, contextlib.redirect_stdout(out):
            self.tool.assign_id(bus, old, new)
        return out.getvalue()

    def refused(self, sim, old, new):
        with self.assertRaises(SystemExit) as ctx:
            self.assign(sim, old, new)
        self.assertEqual(sim.write_log, [])
        return str(ctx.exception)

    def test_a_factory_servo_gets_its_id_with_the_lock_around_it(self):
        sim = self.loose((1, 2000))
        out = self.assign(sim, 1, 11)
        self.assertEqual(writes(sim), [(1, 55, "00"), (1, 5, "0b"), (11, 55, "01")])
        self.assertEqual([s.id for s in sim.servos], [11])
        sim.brown_out()
        self.assertEqual(sim.servos[0].id, 11, "written with Lock 0: a power cycle keeps it")
        self.assertIn("STS3215 (777)", out)
        self.assertIn("6,0 V", out)

    def test_refuses_with_zero_or_two_responders(self):
        for name, sim, old in (("empty", self.loose(), 1),
                               ("two ids", self.loose((1, 2000), (12, 2100)), 1),
                               ("the target taken", self.loose((1, 2000), (11, 2100)), 1),
                               ("the other one asked", self.loose((2, 2000)), 1),
                               ("two servos with one id", self.loose((1, 2000), (1, 3111)), 1)):
            with self.subTest(case=name):
                self.assertIn("[FEHLER]", self.refused(sim, old, 11))

    def test_a_leader_id_is_given_only_on_the_leaders_supply(self):
        sim = self.loose((1, 2000))
        sim.servo(1).voltage_dv = FOLLOWER_DV
        self.assertIn("12-V-Netzteil des Follower-Arms", self.refused(sim, 1, 16))
        self.assign(sim, 1, 2)          # a follower spare on its own 12 V supply
        self.assertEqual([s.id for s in sim.servos], [2])

    def test_a_foreign_device_is_not_written(self):
        sim = self.loose((1, 2000))
        sim.servo(1).poke(3, 1234, 2)
        self.assertIn("1234", self.refused(sim, 1, 2))

    def test_a_servo_the_leader_does_not_take_gets_no_leader_id(self):
        sim = self.loose((1, 2000))
        sim.servo(1).poke(3, STS3250, 2)
        self.assertIn("2825", self.refused(sim, 1, 12))

    def test_a_follower_spare_of_the_high_load_model_gets_its_id(self):
        sim = self.loose((1, 2000))
        sim.servo(1).poke(3, STS3250, 2)
        sim.servo(1).voltage_dv = FOLLOWER_DV
        self.assign(sim, 1, 2)
        self.assertEqual([s.id for s in sim.servos], [2])

    def test_an_empty_answer_names_the_supply_and_the_double_id(self):
        message = self.refused(self.loose(), 1, 11)
        self.assertIn("Versorgung", message)
        self.assertIn("derselben ID", message)

    def test_a_limp_servo_never_gets_a_follower_id(self):
        # A leader's windows are the follower's: the driver would boot with a joint that has no torque.
        arm_sim = leader()
        provision(self.tool, arm_sim, role="leader")
        arm_sim.brown_out()
        servo = arm_sim.servo(11)
        for new in FOLLOWER:
            for level in (1, 0):
                with self.subTest(new=new, level=level):
                    sim = fs.SimBus(fs.SimClock())
                    servo.poke(8, level)
                    servo.power_on()            # its own clock of the last bus is over
                    sim.add_servo(servo)
                    message = self.refused(sim, 11, new)
                    self.assertIn("Register 16", message)
                    self.assertIn("Follower", message)
        servo.poke(8, 1)
        servo.power_on()
        sim = fs.SimBus(fs.SimClock())
        sim.add_servo(servo)
        self.assign(sim, 11, 12)        # a leader spare keeps a leader id
        self.assertEqual([s.id for s in sim.servos], [12])

    def test_a_follower_spare_made_limp_by_mistake_has_a_way_back(self):
        # limp-loose on a new spare: its factory window stops the driver's boot probe, and provisioning the follower
        # writes its Max_Torque_Limit.
        servo = fs.factory_servo(1, STS3215, raw=2000)
        servo.voltage_dv = LEADER_DV
        servo.poke(16, 0, 2)
        servo.power_on()
        sim = fs.SimBus(fs.SimClock())
        sim.add_servo(servo)
        self.assign(sim, 1, 3)
        self.assertEqual([s.id for s in sim.servos], [3])

    def test_a_slow_commit_or_one_lost_reply_is_not_taken_for_a_refusal(self):
        for commit_ms in (410, 900):
            with self.subTest(commit_ms=commit_ms):
                sim = fs.SimBus(fs.SimClock(), eeprom_commit_ms=commit_ms)
                servo = fs.factory_servo(1, STS3215, raw=2000)
                servo.voltage_dv = LEADER_DV
                sim.add_servo(servo)
                self.assign(sim, 1, 11)
                sim.brown_out()
                self.assertEqual([s.id for s in sim.servos], [11])
        sim = self.loose((1, 2000))
        sim.drop_replies(11, count=2)
        self.assign(sim, 1, 11)
        self.assertEqual([s.id for s in sim.servos], [11])

    def test_no_single_fault_ends_in_a_traceback_or_a_false_success(self):
        def build(level):
            sim = self.loose((1, 2000))
            sim.servo(1).poke(8, level)
            return sim

        for level in (1, 0):
            reference = build(level)
            self.assign(reference, 1, 11)
            for kind in ("lost", "drop", "corrupt", "dip"):
                for n in range(len(reference.packets)):
                    sim = build(level)
                    sim.add_rule(At(n, kind))
                    try:
                        self.assign(sim, 1, 11)
                    except SystemExit as stopped:
                        self.assertIn("[FEHLER]", str(stopped), (level, kind, n))
                        continue
                    sim.brown_out()
                    self.assertEqual([(s.id, s.peek(8)) for s in sim.servos], [(11, 1)], (level, kind, n))

    def test_a_supply_dip_before_the_id_write_is_reported(self):
        sim = self.loose((1, 2000))
        sim.add_rule(DipBefore(1, 5))
        with self.assertRaises(SystemExit) as ctx:
            self.assign(sim, 1, 11)
        self.assertIn("Netzteil", str(ctx.exception))

    def test_two_servos_with_one_id_of_which_one_misses_the_write(self):
        sim = self.loose((1, 2000), (1, 2000))
        deaf = sim.servos[1]

        class Deaf(fs.Rule):
            def on_write(self, sim_, servo, addr, data):
                return servo is deaf and addr == 5

        sim.add_rule(Deaf())
        with self.assertRaises(SystemExit) as ctx:
            self.assign(sim, 1, 11)
        self.assertIn("ID 11", str(ctx.exception))

    def test_a_servo_at_the_last_scanned_id_counts(self):
        self.assertIn("[1, 20]", self.refused(self.loose((1, 2000), (20, 2100)), 1, 11))

    def test_it_says_what_it_cannot_see(self):
        out = self.assign(self.loose((1, 2000)), 1, 11)
        self.assertIn("derselben ID nicht unterscheiden", out)

    def test_a_level_0_servo_is_renamed_too(self):
        sim = self.loose((1, 2000))
        sim.servo(1).poke(8, 0)
        self.assign(sim, 1, 11)
        self.assertEqual([(s.id, s.peek(8), s.peek(55)) for s in sim.servos], [(11, 1, 1)])
        sim.brown_out()
        self.assertEqual((sim.servos[0].id, sim.servos[0].peek(8)), (11, 1))

    def test_a_garbled_or_lost_acknowledgement_is_settled_by_the_reads(self):
        for effect in ("corrupt", "drop"):
            with self.subTest(effect=effect):
                sim = self.loose((1, 2000))

                class Ack(fs.Rule):
                    def on_reply(self, sim_, servo, pkt):
                        return effect if pkt.instr == fs.WRITE and pkt.params[0] == 5 else None

                sim.add_rule(Ack())
                self.assign(sim, 1, 11)
                self.assertEqual([s.id for s in sim.servos], [11])

    def test_an_id_that_did_not_change_is_reported(self):
        sim = self.loose((1, 2000))
        sim.ignore_writes(1, 5)
        with self.assertRaises(SystemExit) as ctx:
            self.assign(sim, 1, 11)
        self.assertIn("ID 11", str(ctx.exception))
        self.assertEqual([s.id for s in sim.servos], [1])


class LimpLoose(unittest.TestCase):
    """``limp-loose``: one loose sample servo (the C001 / C044 / C046 comparison) made a torque-free sensor —
    no leader, no record."""

    def setUp(self):
        self.tool = load_tool()

    def loose(self, sid=1, *, dv=LEADER_DV, model=STS3215):
        sim = fs.SimBus(fs.SimClock())
        servo = fs.factory_servo(sid, model, raw=1234)
        servo.voltage_dv = dv
        sim.add_servo(servo)
        return sim

    def limp(self, sim, sid=1):
        out = io.StringIO()
        with on_sim(self.tool, sim) as bus, contextlib.redirect_stdout(out):
            self.tool.limp_loose(bus, sid)
        return out.getvalue()

    def refused(self, sim, sid=1):
        with self.assertRaises(SystemExit) as ctx:
            self.limp(sim, sid)
        self.assertEqual(sim.write_log, [])
        return str(ctx.exception)

    def test_only_the_torque_limit_is_written(self):
        sim = self.loose()
        out = self.limp(sim)
        self.assertEqual(writes(sim), [(1, 55, "00"), (1, 16, "0000"), (1, 55, "01")])
        sim.brown_out()
        self.assertEqual((sim.servo(1).peek(16, 2), sim.servo(1).peek(48, 2)), (0, 0))
        self.assertEqual(sim.servo(1).window(), (0, 4095), "no window, no offset: not provisioned")
        self.assertIn("kein Leader-Arm", out)
        self.assertIn("aus- und wieder einschalten", out)
        for fact in ("STS3215 (777)", "Firmware 3.10", "6,0 V", "4,0–14,0 V"):
            self.assertIn(fact, out)

    def test_a_torqued_or_mute_servo(self):
        sim = self.loose()
        sim.servo(1).poke(40, 1)
        sim.servo(1).poke(8, 0)
        self.limp(sim)
        self.assertEqual(writes_to(sim, 40), [(1, 0)])
        self.assertEqual((sim.servo(1).peek(16, 2), sim.servo(1).peek(8), sim.servo(1).peek(55)), (0, 1, 1))

    def test_a_mirrored_follower_window_is_refused_too(self):
        sim = self.loose()
        sim.servo(1).poke_u16(11, 3072)         # min 0 as from the factory, max not
        self.assertIn("3072", self.refused(sim))

    def test_no_single_fault_ends_in_a_traceback_or_a_false_success(self):
        def build(level):
            sim = self.loose()
            sim.servo(1).poke(8, level)
            return sim

        for level in (1, 0):
            reference = build(level)
            self.limp(reference)
            for kind in ("lost", "drop", "corrupt", "dip"):
                for n in range(len(reference.packets)):
                    sim = build(level)
                    sim.add_rule(At(n, kind))
                    try:
                        self.limp(sim)
                    except SystemExit as stopped:
                        self.assertIn("[FEHLER]", str(stopped), (level, kind, n))
                        continue
                    sim.brown_out()
                    self.assertEqual((sim.servo(1).peek(16, 2), sim.servo(1).peek(8)), (0, 1), (level, kind, n))

    def test_refused_before_any_write(self):
        provisioned = self.loose()
        provisioned.servo(1).poke_u16(9, 2048)          # a follower spare's joint-2 window
        two = self.loose()
        two.add_servo(fs.factory_servo(2, STS3215))
        for name, sim, words in (("two servos", two, "[1, 2]"),
                                 ("12 V", self.loose(dv=FOLLOWER_DV), "12,0 V"),
                                 ("a STS3250", self.loose(model=STS3250), "2825"),
                                 ("provisioned", provisioned, "2048")):
            with self.subTest(case=name):
                self.assertIn(words, self.refused(sim))


class Persisting(unittest.TestCase):
    def setUp(self):
        self.tool = load_tool()

    def test_a_leader_never_overwrites_the_followers_record(self):
        rows = []

        class Query:
            def upsert(self, row):
                rows.append(row)
                return self

            def execute(self):
                return None

        fake = types.ModuleType("supabase")
        fake.create_client = lambda url, key: types.SimpleNamespace(table=lambda name: Query())
        fol, _ = provision(self.tool, follower(), serial="V1-0001")
        lead, _ = provision(self.tool, leader(), role="leader", serial="V1-0001")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"supabase": fake}), \
                mock.patch.dict(os.environ, {"SUPABASE_URL": "u", "SUPABASE_SERVICE_ROLE_KEY": "k"}), \
                contextlib.redirect_stdout(io.StringIO()):
            a = self.tool.persist(fol, self.tool.Path(tmp))
            b = self.tool.persist(lead, self.tool.Path(tmp))
            self.assertEqual((a.name, b.name), ("V1-0001.json", "V1-0001-leader.json"))
            self.assertEqual(json.loads(a.read_text(encoding="utf-8"))["role"], "follower")
            self.assertEqual(json.loads(b.read_text(encoding="utf-8"))["arm_serial"], "V1-0001")
        self.assertEqual([row["arm_serial"] for row in rows], ["V1-0001", "V1-0001-leader"])


class CommandLine(unittest.TestCase):
    """``main`` as typed, the port a simulated bus."""

    def setUp(self):
        self.tool = load_tool()

    def run_main(self, sim, argv):
        fb = dh.load_bus(sim.clock.time_module())
        opened = fb.FeetechBus
        fb.FeetechBus = lambda port, timeout_s=0.02: opened(port, timeout_s=timeout_s,
                                                             serial_factory=sim.serial_factory())
        out = io.StringIO()
        with mock.patch.object(self.tool, "fb", fb), contextlib.redirect_stdout(out):
            code = self.tool.main(argv)
        return code, out.getvalue()

    def test_role_leader_ends_with_the_power_cycle_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_main(leader(), ["--role", "leader", "--port", "sim", "--serial", "V1L-0001",
                                                 "--out", tmp])
            self.assertEqual(code, 0)
            self.assertEqual(out.rstrip().splitlines()[-1], CLOSING_DE)
            self.assertNotIn(FOLLOWER_CLOSING_DE, out)
            self.assertEqual(sorted(os.listdir(tmp)), ["V1L-0001-leader.json"])

    def test_the_follower_command_is_todays(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_main(follower(), ["--port", "sim", "--serial", "V1-0001", "--out", tmp])
            self.assertEqual(code, 0)
            self.assertEqual(out.rstrip().splitlines()[-1], FOLLOWER_CLOSING_DE)
            self.assertEqual(sorted(os.listdir(tmp)), ["V1-0001.json"])

    def test_the_subcommands(self):
        sim = fs.SimBus(fs.SimClock())
        sim.add_servo(fs.factory_servo(1, STS3215))
        sim.servo(1).voltage_dv = LEADER_DV
        code, _out = self.run_main(sim, ["assign-id", "--port", "sim", "--from", "1", "--to", "11"])
        self.assertEqual((code, sim.servos[0].id), (0, 11))
        code, _out = self.run_main(sim, ["limp-loose", "--port", "sim", "--id", "11"])
        self.assertEqual((code, sim.servos[0].peek(16, 2)), (0, 0))

    def test_bad_arguments_open_nothing(self):
        for argv in (["--role", "both", "--port", "sim", "--serial", "x"],
                     ["assign-id", "--port", "sim", "--from", "1", "--to", "21"],
                     ["assign-id", "--port", "sim", "--from", "0", "--to", "11"],
                     ["assign-id", "--port", "sim", "--from", "11", "--to", "11"],
                     ["limp-loose", "--port", "sim", "--id", "254"]):
            with self.subTest(argv=argv):
                fb = types.SimpleNamespace(FeetechBus=mock.Mock(side_effect=AssertionError("opened")))
                with mock.patch.object(self.tool, "fb", fb), contextlib.redirect_stderr(io.StringIO()), \
                        self.assertRaises(SystemExit) as ctx:
                    self.tool.main(argv)
                self.assertEqual(ctx.exception.code, 2)

    def test_the_help_names_the_subcommands(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            self.tool.main(["--help"])
        for word in ("--role", "assign-id", "limp-loose"):
            self.assertIn(word, out.getvalue())


if __name__ == "__main__":
    unittest.main()
