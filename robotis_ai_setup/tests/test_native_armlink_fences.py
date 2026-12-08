# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's structural fences (spec B, B13 acceptance 3; FX-E5; appendix protocol §6.5).

``LeaderBusHasNoWritePath``: the leader bus can only read. Its source and ``leader.py``'s name no write
instruction and call no write but one — the port write inside ``LeaderBus._send``, whose first statement
refuses every instruction byte but PING, READ and SYNC_READ — and that refusal holds at run time, before a
byte leaves, for a WRITE given as the literal 3 as much as by name; a mutant of ``leader_bus.py`` without it is
caught by the same check. No other module of ``edubotics_armlink`` builds a Feetech packet.
``NothingElseReachesTheLeadersPort`` (owner decision D2, review finding AL-5): the leader link carries the
read-only bus alone and the bus shows nothing but its reads and ``close``; across EVERY module of the package
each port write is one of the four named sends, no object's private transport is touched from outside it, and
``_send`` refuses an id or a parameter byte that could frame a packet of its own inside its own.
``ShippedPackage``: ``edubotics_armlink`` imports neither the dev doubles (``edubotics_devboard``) nor the bench
tools, and no provisioning (``PROV_``) message is named outside ``passthrough_client.py`` (B10's).
"""

from __future__ import annotations

import ast
import glob
import importlib.util
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_ARMLINK = os.path.join(_REPO, "native", "armlink")
for _p in (os.path.join(_REPO, "native", "protocol"), _ARMLINK):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import discovery as D  # noqa: E402
from edubotics_armlink import leader_bus as lb  # noqa: E402

PACKAGE = os.path.join(_ARMLINK, "edubotics_armlink")
LEADER_BUS = os.path.join(PACKAGE, "leader_bus.py")
LEADER = os.path.join(PACKAGE, "leader.py")
FORBIDDEN_NAMES = {"INSTR_WRITE", "INSTR_SYNC_WRITE", "build_packet"}
WRITE_CALLS = {"write", "sync_write", "writelines", "send", "sendall"}
PASSTHROUGH = "passthrough_client.py"


def _tree(path):
    with open(path, encoding="utf-8") as fh:
        return ast.parse(fh.read(), filename=path)


def _docstrings(tree) -> set:
    """The ids of the docstring constants of ``tree`` (a docstring names, it does not reference)."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def _package_modules():
    return sorted(glob.glob(os.path.join(PACKAGE, "*.py")))


def _write_calls(tree):
    """Every call ``….write(…)`` (or any other sending method) in ``tree``, with its enclosing function."""
    out = []

    def walk(node, function):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function
            if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                    and child.func.attr in WRITE_CALLS):
                out.append((inner, child))
            walk(child, inner)

    walk(tree, None)
    return out


class _RecordingTransport:
    """A transport that records every byte the leader bus hands it."""

    def __init__(self):
        self.written = []
        self.port = self

    def write(self, data):
        self.written.append(bytes(data))

    def read_chunk(self):
        return b"", 0

    def reset_input_buffer(self):
        pass


def _send_refuses_writes(module) -> None:
    """``module.LeaderBus._send`` refuses WRITE (3) and SYNC_WRITE (0x83), and every other byte but the three
    reads, before anything is written; raises AssertionError otherwise."""
    for instr in [0x03, 0x83] + [i for i in range(256) if i not in (0x01, 0x02, 0x82, 0x03, 0x83)]:
        transport = _RecordingTransport()
        bus = module.LeaderBus(transport)
        try:
            bus._send(instr, 11, b"\x28\x01")
        except module.LeaderWriteRefused:
            pass
        else:
            raise AssertionError(f"instruction 0x{instr:02x} was not refused")
        if transport.written:
            raise AssertionError(f"instruction 0x{instr:02x}: bytes left before the refusal")
    for instr in (0x01, 0x02, 0x82):
        transport = _RecordingTransport()
        module.LeaderBus(transport)._send(instr, module.BROADCAST_ID if instr == 0x82 else 11, b"\x38\x02")
        if len(transport.written) != 1:
            raise AssertionError(f"the read 0x{instr:02x} was not sent")


def _mutant_without_allowlist():
    """``leader_bus.py`` with ``_send``'s first statement removed, loaded as a module of its own."""
    tree = _tree(LEADER_BUS)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_send":
            node.body = node.body[1:]
    ast.fix_missing_locations(tree)
    spec = importlib.util.spec_from_loader("_leader_bus_mutant", loader=None, origin=LEADER_BUS)
    module = importlib.util.module_from_spec(spec)
    module.__package__ = "edubotics_armlink"
    exec(compile(tree, LEADER_BUS, "exec"), module.__dict__)  # noqa: S102 (a test mutant of our own file)
    return module


class LeaderBusHasNoWritePath(unittest.TestCase):
    def test_no_write_names(self):
        for path in (LEADER_BUS, LEADER):
            with self.subTest(os.path.basename(path)):
                tree = _tree(path)
                names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
                names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
                names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
                self.assertEqual(names & FORBIDDEN_NAMES, set())
                calls = _write_calls(tree)
                if path == LEADER:
                    self.assertEqual(calls, [], "leader.py sends nothing itself")

    def test_one_write_inside_send_after_the_allowlist(self):
        calls = _write_calls(_tree(LEADER_BUS))
        self.assertEqual(len(calls), 1, [ast.unparse(c) for _f, c in calls])
        function, call = calls[0]
        self.assertEqual(function, "_send")
        self.assertEqual(ast.unparse(call.func), "self._transport.write")
        send = next(n for n in ast.walk(_tree(LEADER_BUS)) if isinstance(n, ast.FunctionDef) and n.name == "_send")
        first = send.body[0]
        self.assertIsInstance(first, ast.If, "the allowlist is _send's first statement")
        self.assertEqual(ast.unparse(first.test), "instr not in READ_ONLY_INSTRUCTIONS")
        self.assertIsInstance(first.body[0], ast.Raise)
        self.assertEqual(lb.READ_ONLY_INSTRUCTIONS, frozenset({0x01, 0x02, 0x82}))

    def test_send_refuses_every_write_at_run_time(self):
        _send_refuses_writes(lb)

    def test_a_mutant_without_the_allowlist_is_caught(self):
        with self.assertRaises(AssertionError):
            _send_refuses_writes(_mutant_without_allowlist())

    def test_no_other_module_builds_a_feetech_packet(self):
        for path in _package_modules():
            if path == LEADER_BUS:
                continue
            with self.subTest(os.path.basename(path)):
                tree = _tree(path)
                headers = [n for n in ast.walk(tree) if isinstance(n, ast.Constant)
                           and isinstance(n.value, bytes) and n.value.startswith(b"\xff\xff")]
                self.assertEqual(headers, [])


# Every call that writes to a port, by module, function and call: the board client's and the leader bus's one
# send each, the transport's own write and discovery's PROBE (on a port that answered no PING).
PORT_WRITES = sorted([
    ("board_client.py", "_send", "self._transport.write"),
    ("discovery.py", "probe_board", "transport.write"),
    ("discovery.py", "probe_board", "transport.write"),
    ("leader_bus.py", "_send", "self._transport.write"),
    ("transport.py", "write", "self.port.write"),
])
LEADER_BUS_PUBLIC = {"ping", "read", "read_u16", "sync_read", "close"}


class NothingElseReachesTheLeadersPort(unittest.TestCase):
    def test_the_link_carries_the_bus_alone(self):
        self.assertEqual(D.LeaderLink._fields, ("device", "bus"))

    def test_the_bus_shows_its_reads_and_close_only(self):
        bus = lb.LeaderBus(_RecordingTransport())
        self.assertEqual({name for name in dir(bus) if not name.startswith("_")}, LEADER_BUS_PUBLIC)

    def test_every_port_write_of_the_package_is_a_named_send(self):
        found = []
        for path in _package_modules():
            for function, call in _write_calls(_tree(path)):
                found.append((os.path.basename(path), function, ast.unparse(call.func)))
        self.assertEqual(sorted(found), PORT_WRITES)

    def test_a_private_transport_stays_private(self):
        for path in _package_modules():
            with self.subTest(os.path.basename(path)):
                for node in ast.walk(_tree(path)):
                    if isinstance(node, ast.Attribute) and node.attr == "_transport":
                        self.assertEqual(ast.unparse(node.value), "self", ast.unparse(node))

    def test_send_refuses_an_id_or_a_byte_that_could_frame_a_packet(self):
        for instr, sid, params in ((0x01, 0xFF, b""), (0x01, 0xFE, b""), (0x02, 254, b"\x38\x02"),
                                   (0x02, 11, b"\xff\x02"), (0x82, 0xFE, b"\x38\x02\x0b\xff"),
                                   (0x82, 11, b"\x38\x02\x0b")):
            with self.subTest(instr=instr, sid=sid, params=params.hex()):
                transport = _RecordingTransport()
                with self.assertRaises(lb.LeaderWriteRefused):
                    lb.LeaderBus(transport)._send(instr, sid, params)
                self.assertEqual(transport.written, [])
        for instr, sid, params in ((0x01, 0, b""), (0x01, 253, b""), (0x02, 16, b"\x38\x02"),
                                   (0x82, 0xFE, b"\x38\x02" + bytes(range(11, 17)))):
            transport = _RecordingTransport()
            lb.LeaderBus(transport)._send(instr, sid, params)
            self.assertEqual(len(transport.written), 1)


class ShippedPackage(unittest.TestCase):
    def test_no_dev_double_or_bench_import(self):
        for path in _package_modules():
            with self.subTest(os.path.basename(path)):
                for node in ast.walk(_tree(path)):
                    if isinstance(node, ast.Import):
                        modules = [a.name for a in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        modules = [node.module or ""]
                    else:
                        continue
                    for module in modules:
                        top = module.split(".")[0]
                        self.assertNotIn(top, ("edubotics_devboard", "bench", "native"), module)

    def test_no_provisioning_message_outside_the_passthrough_client(self):
        for path in _package_modules():
            if os.path.basename(path) == PASSTHROUGH:
                continue
            with self.subTest(os.path.basename(path)):
                tree = _tree(path)
                docstrings = _docstrings(tree)
                for node in ast.walk(tree):
                    if id(node) in docstrings:
                        continue
                    text = (node.value if isinstance(node, ast.Constant) and isinstance(node.value, str)
                            else node.id if isinstance(node, ast.Name)
                            else node.attr if isinstance(node, ast.Attribute) else "")
                    self.assertNotIn("PROV_", text)


if __name__ == "__main__":
    unittest.main()
