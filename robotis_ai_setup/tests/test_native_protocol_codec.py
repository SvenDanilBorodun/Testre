# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board protocol's two codecs against the shared vectors (spec B, B01 acceptance 2, 4, 10–13).

The vectors' bytes come from ``render.py``'s own plain serialiser, the Python codec is a
table-driven engine and the C codec is generated code, so a case passes only when three
implementations agree. The C side is built here with the sanitisers; without a compiler the
C half skips locally and FAILS under GitHub Actions.
"""

from __future__ import annotations

import ast
import copy
import io
import json
import os
import re
import sys
import tokenize
import types
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
_HOST = os.path.join(_REPO, "native", "firmware", "host")
sys.path.insert(0, _PROTOCOL)
sys.path.insert(0, _HOST)

import hostbuild  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import _generated as codec  # noqa: E402
from edubotics_boardproto import codes, frame  # noqa: E402

VECTORS = os.path.join(_PROTOCOL, "vectors", "codec_v0.json")


def _cases():
    with open(VECTORS, encoding="utf-8") as fh:
        return json.load(fh)


def _need_cc(test):
    """A missing C compiler fails under GitHub Actions and skips (with its reason) elsewhere."""
    if hostbuild.compiler() is not None:
        return
    reason = "no C compiler (cc) on PATH: the C codec is not checked here"
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail(reason)
    print(f"\nSKIP: {reason}", file=sys.stderr)
    test.skipTest(reason)


def _run_c(test, *args, extra_flags=()):
    _need_cc(test)
    binary = hostbuild.build(extra_flags)
    result = hostbuild.run(binary, *args)
    test.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    test.assertNotIn("runtime error", result.stderr)
    test.assertNotIn("AddressSanitizer", result.stderr)
    return result.stdout


class CodecVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _cases()
        cls.cases = cls.doc["cases"]

    def _python_mismatches(self):
        bad = []
        for case in self.cases:
            kind = case["kind"]
            label = f"{kind} {case.get('name', case.get('drop'))} {case.get('label', '')}".strip()
            try:
                self._check_one(case)
            except AssertionError as exc:
                bad.append(f"{label}: {exc}")
        return bad

    def _check_one(self, case):
        kind = case["kind"]
        if kind == "crc":
            assert frame.crc32(bytes.fromhex(case["data"])) == int(case["crc"], 16), "crc32"
        elif kind == "cobs":
            data, enc = bytes.fromhex(case["data"]), bytes.fromhex(case["enc"])
            assert frame.cobs_encode(data) == enc, "encode"
            assert frame.cobs_decode(enc) == data, "decode"
        elif kind == "cobs_reject":
            try:
                frame.cobs_decode(bytes.fromhex(case["enc"]))
            except frame.FrameError:
                return
            raise AssertionError("accepted")
        elif kind == "frame_reject":
            try:
                frame.decode_frame(bytes.fromhex(case["enc"]))
            except frame.FrameError as exc:
                assert exc.reason == case["reason"], f"reason {exc.reason}"
                return
            raise AssertionError("accepted")
        elif kind == "msg":
            name, payload = case["name"], bytes.fromhex(case["payload"])
            fields = codec.from_json(name, case["fields"])
            assert codec.encode(name, fields) == (case["type"], payload), "encode(fields) != payload"
            got_name, got = codec.decode(case["type"], payload)
            assert got_name == name and codec.to_json(name, got) == case["fields"], "decode(payload) != fields"
            assert codec.flat(name, got) == case["flat"], "flat"
            packet = frame.Packet(case["type"], payload, case["seq"])
            if "frame" in case:
                assert frame.encode_frame(packet) == bytes.fromhex(case["frame"]), "frame"
                events = frame.StreamDecoder().feed_events(bytes.fromhex(case["frame"]))
                assert [e.packet for e in events] == [packet], "stream"
            else:
                assert frame.encode_ipc(packet) == bytes.fromhex(case["body"]), "ipc body"
                assert frame.decode_ipc(bytes.fromhex(case["body"])) == packet, "ipc decode"
        elif kind == "msg_reject":
            try:
                codec.decode(case["type"], bytes.fromhex(case["payload"]))
            except codec.MessageError as exc:
                assert exc.reason == case["reason"], f"reason {exc.reason}"
                return
            raise AssertionError("accepted")
        elif kind == "ipc_reject":
            try:
                frame.decode_ipc(bytes.fromhex(case["body"]))
            except frame.FrameError as exc:
                assert exc.reason == case["reason"], f"reason {exc.reason}"
                return
            raise AssertionError("accepted")
        elif kind == "dfu_resume":
            name, fields = codec.decode(codec.TYPE_ACK, bytes.fromhex(case["payload"]))
            assert fields["result"] == codes.DFU_OFFSET and fields["detail"] * 512 == case["drop"] * 512, "detail"
            assert codec.encode(name, fields)[1] == bytes.fromhex(case["payload"]), "re-encode"
        else:
            raise AssertionError(f"unknown kind {kind}")

    def test_c_and_python_agree(self):
        self.assertEqual(self._python_mismatches(), [])
        out = _run_c(self, "vectors", VECTORS)
        self.assertIn(" 0 mismatches", out)
        self.assertIn(f"{len(self.cases)} cases", out)
        # char signedness must not matter: the same file with -funsigned-char (D-B15).
        out = _run_c(self, "vectors", VECTORS, extra_flags=("-funsigned-char",))
        self.assertIn(" 0 mismatches", out)

    def test_every_message_has_its_cases(self):
        by_name = {}
        for case in self.cases:
            if case["kind"] == "msg":
                by_name.setdefault(case["name"], set()).add(case.get("label"))
        for message in codec.MESSAGES:
            with self.subTest(message=message["name"]):
                labels = by_name.get(message["name"], set())
                self.assertTrue(labels, "no vector")
                if message["name"] != "PROBE":
                    self.assertTrue({"min", "mixed"} <= labels, labels)

    def test_the_vectors_name_their_schema(self):
        self.assertEqual(self.doc["schema_hash"], codec.SCHEMA_HASH.hex())
        self.assertEqual(self.doc["protocol_version"], codec.BP_PROTOCOL_VERSION)

    def test_crc_and_cobs_edge_cases_are_in_the_vectors(self):
        crc = {c["name"]: c for c in self.cases if c["kind"] == "crc"}
        self.assertEqual(crc["check"]["data"], b"123456789".hex())
        self.assertEqual(crc["check"]["crc"], "cbf43926")
        cobs = {c["name"]: bytes.fromhex(c["data"]) for c in self.cases if c["kind"] == "cobs"}
        self.assertIn(b"", cobs.values())
        self.assertTrue(any(len(v) == 1 for v in cobs.values()))
        for n in (254, 255, 256):
            self.assertTrue(any(len(v) == n and 0 not in v for v in cobs.values()), n)
        self.assertTrue(any(v and set(v) == {0} for v in cobs.values()))


class Dfu512(unittest.TestCase):
    def test_resume_detail_is_exact(self):
        cases = _cases()["cases"]
        dfu = [c for c in cases if c["kind"] == "msg" and c["name"] == "DFU_DATA"]
        lengths = {len(bytes.fromhex(c["fields"]["data"])): c for c in dfu}
        self.assertIn(512, lengths)
        last = [c for c in dfu if c["label"] == "last_chunk"]
        self.assertEqual(len(last), 1)
        self.assertLess(len(bytes.fromhex(last[0]["fields"]["data"])), 512)
        self.assertGreater(last[0]["fields"]["offset"], 0)
        self.assertEqual(last[0]["fields"]["offset"] % 512, 0)

        drops = {c["drop"]: c for c in cases if c["kind"] == "dfu_resume"}
        self.assertEqual(sorted(drops), list(range(1, 4000)))
        for drop, case in drops.items():
            name, fields = codec.decode(codec.TYPE_ACK, bytes.fromhex(case["payload"]))
            self.assertEqual(name, "ACK")
            self.assertEqual(fields["result"], codes.DFU_OFFSET)
            bytes_written = 512 * drop
            self.assertEqual(fields["detail"] * 512, bytes_written)
        self.assertLessEqual(3999 * 512, 0xFFFF * 512)

        good = codec.encode("DFU_DATA", {"cmd_id": 1, "offset": 1024, "data": bytes(512)})[1]
        with self.assertRaises(codec.MessageError) as ctx:     # 513 bytes of data
            codec.decode(codec.TYPE_DFU_DATA, good[:8] + (513).to_bytes(2, "little") + good[10:] + b"\x00")
        self.assertEqual(ctx.exception.reason, codec.MSG_REJECT_BAD_VALUE)
        with self.assertRaises(codec.MessageError) as ctx:     # an offset off the 512-byte grid
            codec.decode(codec.TYPE_DFU_DATA, good[:4] + (1000).to_bytes(4, "little") + good[8:])
        self.assertEqual(ctx.exception.reason, codec.MSG_REJECT_BAD_VALUE)
        with self.assertRaises(codec.EncodeError):
            codec.encode("DFU_DATA", {"cmd_id": 1, "offset": 0, "data": bytes(513)})
        with self.assertRaises(codec.EncodeError):
            codec.encode("DFU_DATA", {"cmd_id": 1, "offset": 100, "data": bytes(512)})
        rejects = {c["name"] for c in cases if c["kind"] == "msg_reject"}
        self.assertTrue({"dfu_data_513_bytes", "dfu_data_offset_not_on_512"} <= rejects)


class Deadlines(unittest.TestCase):
    RAM = ("ENERGISE", "TORQUE_OFF", "TRAJ", "MODE", "STOP", "CLEAR_LATCH", "CONFIG", "REBOOT")

    def test_every_command_type_has_a_deadline(self):
        commands = [m for m in codec.MESSAGES
                    if m["dir"] == "H2B" and any(f["name"] == "cmd_id" for f in m["fields"])]
        self.assertGreaterEqual(len(commands), 19)
        for m in commands:
            with self.subTest(command=m["name"]):
                rule = codec.ACK_RULES.get(m["name"])
                self.assertIsNotNone(rule)
                self.assertGreater(rule["deadline_ms"], 0)
                self.assertIn(rule["resends"], (1, 2))
                if rule["class"] == "flash":
                    self.assertGreaterEqual(rule["deadline_ms"], 1000)
                    self.assertEqual(rule["resends"], 1)
                if rule["class"] == "ram":
                    self.assertEqual((rule["deadline_ms"], rule["resends"]), (100, 2))
        for name in self.RAM:
            self.assertEqual(codec.ACK_RULES[name]["class"], "ram", name)
        for name in ("DFU_BEGIN", "DFU_END"):
            self.assertGreaterEqual(codec.ack_deadline_ms(name), 5000)
        for name in ("DFU_DATA", "DFU_CONFIRM", "PROV_CHALLENGE", "PROV_UNLOCK"):
            self.assertEqual(codec.ACK_RULES[name]["class"], "flash", name)
        for timeout in (1, 200, 500):
            self.assertEqual(codec.ack_deadline_ms("PASSTHROUGH", {"timeout_ms": timeout}), timeout + 100)
        for name in ("PROBE", "HELLO", "HEARTBEAT", "SETPOINT"):
            self.assertNotIn(name, codec.ACK_RULES)

    def test_the_c_table_is_the_same(self):
        with open(os.path.join(_REPO, render.OUT_BP_MSGS_C), encoding="utf-8") as fh:
            text = fh.read()
        rows = re.findall(r"\{BP_TYPE_(\w+), (\d+)u, (\d)u, (\d+)u\}", text)
        table = {name: {"resends": int(r), "plus": p == "1", "deadline_ms": int(d)} for name, r, p, d in rows}
        expected = {name: {"resends": rule["resends"], "plus": "plus_field" in rule,
                           "deadline_ms": rule["deadline_ms"]} for name, rule in codec.ACK_RULES.items()}
        self.assertEqual(table, expected)


class SchemaHash(unittest.TestCase):
    def setUp(self):
        self.data = render.load()
        self.base = render.schema_hash(self.data)

    def test_changes_with_any_layout(self):
        swaps = {"u8": "u16", "u16": "u8", "u32": "u16", "u64": "u32", "i16": "i32", "i32": "i16",
                 "f32": "f64", "f64": "f32"}
        def retype(field):
            if field["kind"] in ("scalar", "array"):
                field["type"] = swaps[field["type"]]
            elif field["kind"] in ("char", "bytes"):
                field["kind"] = "bytes" if field["kind"] == "char" else "char"
            elif field["kind"] == "group":
                retype(field["fields"][0])
            elif field["kind"] == "var":
                retype(field["elem"])
            else:
                field["kind"] = "bytes"
                field["count"] = 1

        for index, message in enumerate(self.data["messages"]):
            fields = message["fields"]
            for position in range(len(fields)):
                with self.subTest(message=message["name"], change="type", field=fields[position]["name"]):
                    changed = copy.deepcopy(self.data)
                    retype(changed["messages"][index]["fields"][position])
                    self.assertNotEqual(render.schema_hash(changed), self.base)
            if len(fields) >= 2:
                with self.subTest(message=message["name"], change="order"):
                    changed = copy.deepcopy(self.data)
                    f = changed["messages"][index]["fields"]
                    f[0], f[1] = f[1], f[0]
                    self.assertNotEqual(render.schema_hash(changed), self.base)

    def test_whitespace_and_comments_do_not_change_it(self):
        path = os.path.join(_PROTOCOL, "bp_schema.py")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        inside_string, depth_at = set(), {}      # lines a string spans; bracket depth at a line's first token
        depth = 0
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.STRING and tok.end[0] > tok.start[0]:
                inside_string.update(range(tok.start[0], tok.end[0]))
            depth_at.setdefault(tok.start[0], depth)
            if tok.type == tokenize.OP and tok.string in "([{":
                depth += 1
            elif tok.type == tokenize.OP and tok.string in ")]}":
                depth -= 1
        out = []
        for number, line in enumerate(source.splitlines(), start=1):
            if number not in inside_string and line.strip() and not line.rstrip().endswith("\\"):
                if depth_at.get(number, 0) > 0 and line[:1] == " ":
                    line = "      " + line          # deeper indentation of a continuation line
                line = line + "    # padding comment"
                out.append(line)
                out.append("")
                out.append("# a comment line between statements")
            else:
                out.append(line)
        perturbed = "\n".join(out) + "\n\n\n"
        self.assertNotEqual(perturbed, source)
        ast.parse(perturbed)
        module = types.ModuleType("_perturbed_bp_schema")
        exec(compile(perturbed, path, "exec"), module.__dict__)   # noqa: S102 — the repo's own schema
        self.assertEqual(render.schema_hash(render.load(module)), self.base)

    def test_both_codecs_carry_the_hash(self):
        self.assertEqual(codec.SCHEMA_HASH, self.base)
        self.assertEqual(codec.SCHEMA_HASHES[codec.BP_PROTOCOL_VERSION], self.base)
        with open(os.path.join(_REPO, render.OUT_BP_MSGS_H), encoding="utf-8") as fh:
            header = fh.read()
        init = re.search(r"#define BP_SCHEMA_HASH_INIT \{([^}]*)\}", header).group(1)
        self.assertEqual(bytes(int(x.strip().rstrip("u"), 16) for x in init.split(",")), self.base)

    def test_version_is_one_and_not_zero(self):
        # HELLO_ACK proto_accepted 0 means "refused", so no session can run at version 0.
        self.assertEqual(codec.BP_PROTOCOL_VERSION, 1)
        self.assertFalse(codec.BP_PROTOCOL_FROZEN)


class IpcHeader(unittest.TestCase):
    def test_one_mebibyte_round_trips_and_one_more_is_refused(self):
        self.assertEqual(codec.IPC_MAX_PAYLOAD, 1048576)
        self.assertEqual(codec.IPC_HEADER_SIZE, 8)
        payload = bytes(i * 7 + 3 & 0xFF for i in range(1048576))
        body = frame.encode_ipc(frame.Packet(0x83, payload, 9))
        self.assertEqual(len(body), 1048576 + 12)
        self.assertEqual(frame.decode_ipc(body), frame.Packet(0x83, payload, 9))
        with self.assertRaises(ValueError):
            frame.encode_ipc(frame.Packet(0x83, payload + b"\x01", 9))
        head = bytes([1, 0x83, 9, 0]) + (1048577).to_bytes(4, "little") + payload + b"\x01"
        with self.assertRaises(frame.FrameError) as ctx:
            frame.decode_ipc(head + frame.crc32(head).to_bytes(4, "little"))
        self.assertEqual(ctx.exception.reason, frame.REJECT_TOO_LONG)

    def test_the_serial_decoder_still_refuses_more_than_1024(self):
        body = bytes([1, 0x07, 0, 0]) + (1025).to_bytes(2, "little") + bytes((i % 255) + 1 for i in range(1025))
        enc = frame.cobs_encode(body + frame.crc32(body).to_bytes(4, "little"))
        self.assertLessEqual(len(enc), codec.BP_MAX_ENCODED)
        events = frame.StreamDecoder().feed_events(enc + b"\x00")
        self.assertEqual([(e.kind, e.reason) for e in events], [("reject", frame.REJECT_TOO_LONG)])
        with self.assertRaises(ValueError):
            frame.encode_frame(frame.Packet(0x07, bytes(1025)))

    def test_the_c_codec_agrees(self):
        out = _run_c(self, "unit")
        self.assertIn(" 0 failures", out)


class Sizes(unittest.TestCase):
    """The payload and on-wire sizes the spec computed (appendix protocol §1, §3; main spec §12 P45, P56)."""

    PAYLOAD = {"PROBE": 4, "PROBE_ACK": 18, "HELLO": 6, "HELLO_ACK": 175, "HEARTBEAT": 4, "ACK": 8, "ERROR": 8,
               "ENERGISE": 4, "TORQUE_OFF": 6, "TRAJ": 16, "SETPOINT": 32, "MODE": 6, "STOP": 6,
               "CLEAR_LATCH": 6, "CONFIG": 10, "STATE": 83, "HEALTH": 66, "EVENT": 32, "PROV_UNLOCK": 68,
               "DFU_DATA": 10, "DIAG_STATE_RING_ITEM": 43}

    def test_payload_sizes(self):
        for name, size in self.PAYLOAD.items():
            self.assertEqual(codec.min_size(name), size, name)
        self.assertEqual(codec.MESSAGE_BY_NAME["HELLO_ACK"]["size"], "E")
        traj = codec.encode("TRAJ", {"cmd_id": 1, "flags": 0, "purpose": 0, "start_at_us": 0,
                                     "points": [{"t_us": 1, "tick": [0] * 6}] * 60})[1]
        self.assertEqual(len(traj), 16 + 16 * 60)

    def test_wire_sizes(self):
        def worst(name, n):
            return len(frame.encode_frame(frame.Packet(codec.MESSAGE_BY_NAME[name]["id"], b"\xff" * n)))
        self.assertEqual(worst("HEARTBEAT", 4), 16)
        self.assertEqual(worst("STATE", 83), 95)
        self.assertEqual(worst("SETPOINT", 32), 44)
        self.assertEqual(worst("HELLO_ACK", 175), 187)
        self.assertEqual(worst("ACK", 8), 20)
        self.assertEqual(worst("DFU_DATA", 522), 536)


class Codes(unittest.TestCase):
    def test_spot_values_and_ranges(self):
        spot = {"torque_off": 1, "link_stale": 34, "challenge_expired": 39, "non_finite": 50, "schema_mismatch": 70,
                "port_silent": 73, "boot": 100, "setpoint_refused": 117, "ipc_overflow": 125, "ok": 200,
                "torque_limit_ram": 218}
        for name, value in spot.items():
            self.assertEqual(codes.BY_NAME[name].value, value)
        for c in codes.CODES:
            lo, hi = codes.KINDS[c.kind]
            self.assertTrue(lo <= c.value <= hi, c)
        self.assertEqual(len(codes.BY_VALUE), len(codes.CODES))
        for retired in codes.RETIRED:
            self.assertNotIn(retired, codes.BY_VALUE)

    def test_displayed_flags(self):
        hidden = {c.name for c in codes.CODES if not c.displayed}
        self.assertEqual(hidden, {"empty_trajectory", "traj_done", "stop_done", "probe_result", "boot",
                                  "leader_ok", "ipc_overflow", "ok"})
        for c in codes.CODES:
            self.assertEqual(c.sentence_key, c.name if c.displayed else None)
        self.assertTrue(codes.displayed("setpoint_refused"))

    def test_probe_ok_is_not_the_ack_result(self):
        self.assertEqual(codes.RESULT_OK, 0)
        self.assertEqual(codes.PROBE_OK, 200)
        self.assertFalse(hasattr(codes, "OK"))

    def test_the_c_header_has_the_same_codes(self):
        with open(os.path.join(_REPO, render.OUT_BP_CODES_H), encoding="utf-8") as fh:
            text = fh.read()
        defined = {int(v): n for n, v in re.findall(r"#define BP_(?:CODE|PROBE)_(\w+) (\d+)", text)}
        self.assertEqual(defined, {c.value: c.name.upper() for c in codes.CODES})


if __name__ == "__main__":
    unittest.main()
