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
``NothingElseReachesTheLeadersPort`` (owner decision D2, review findings AL-5 and AL-R4): the leader link
carries the read-only bus alone and the bus shows nothing but its reads and ``close``; across EVERY module of the
package each sending attribute (``.write``, ``.send`` …, called or not, and ``getattr(x, "write")``) is one of the
five named sends; ``._transport`` is touched only in a method of the class that owns it, through that method's
own first parameter ``self``, never rebound; no reflection reaches past that (``getattr``/``setattr``/``hasattr``
only with a literal public name; no ``vars``, ``__dict__``, ``attrgetter``, ``eval`` and the like); only
``discovery.py`` opens a port (review AL-R4b: ``open_serial`` named nowhere else, an injected ``opener`` called
nowhere else, pyserial imported only by ``transport.py`` and its port list only by discovery); the bypasses review
AL-R4 and AL-R4b wrote are caught by name; and ``_send`` refuses an id or a parameter byte that could frame a
packet of its own inside its own. These rules guard against accidental and shortcut writes, not against a
determined author: a port can always be written past any AST rule (``os.write`` on its file descriptor, for one).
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


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_ATTRIBUTE_BUILTINS = {"getattr", "setattr", "delattr", "hasattr"}
# Ways to reach an attribute without naming it in the code: none of them has a use in the package.
REFLECTION = {"vars", "__dict__", "__getattribute__", "__setattr__", "attrgetter", "methodcaller", "getattr_static",
              "getmembers", "eval", "exec", "compile", "__import__"}


def _walk(tree):
    """``(node, the functions around it — innermost last —, the innermost class around it or None)`` for every
    node."""
    out = []

    def walk(node, functions, cls):
        for child in ast.iter_child_nodes(node):
            out.append((child, functions, cls))
            if isinstance(child, _FUNCTIONS):
                walk(child, functions + [child], cls)
            elif isinstance(child, ast.ClassDef):
                walk(child, functions, child)
            else:
                walk(child, functions, cls)

    walk(tree, [], None)
    return out


def _write_attributes(tree):
    """Every sending attribute in ``tree`` — ``….write`` (or any other sending name), called or not, and a
    ``getattr(…, "write")`` — with its enclosing function's name and the code that names it."""
    out = []
    for node, functions, _cls in _walk(tree):
        function = functions[-1].name if functions and not isinstance(functions[-1], ast.Lambda) else None
        if isinstance(node, ast.Attribute) and node.attr in WRITE_CALLS:
            out.append((function, ast.unparse(node)))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ATTRIBUTE_BUILTINS
              and len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and node.args[1].value in WRITE_CALLS):
            out.append((function, ast.unparse(node)))
    return out


def _transport_violations(tree):
    """Every ``._transport`` that is not ``self._transport`` in a method of a class that owns it (assigns
    ``self._transport``), ``self`` being that method's first parameter and never rebound in it."""
    owners = set()
    for node, _functions, cls in _walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr == "_transport" and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name) and node.value.id == "self" and cls is not None):
            owners.add(cls.name)
    out = []
    for node, functions, owner in _walk(tree):
        if not (isinstance(node, ast.Attribute) and node.attr == "_transport"):
            continue
        method = functions[-1] if functions else None
        ok = (method is not None and not isinstance(method, ast.Lambda) and owner is not None
              and owner.name in owners and method in owner.body and method.args.args
              and method.args.args[0].arg == "self" and isinstance(node.value, ast.Name) and node.value.id == "self"
              and not any(isinstance(n, ast.Name) and n.id == "self" and isinstance(n.ctx, ast.Store)
                          for n in ast.walk(method)))
        if not ok:
            out.append(ast.unparse(node))
    return out


def _reflection_violations(tree):
    """Every attribute reached by reflection: ``getattr``/``setattr``/``delattr``/``hasattr`` without a literal
    public name, and any use of ``REFLECTION``."""
    out = []
    for node, _functions, _cls in _walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ATTRIBUTE_BUILTINS:
            name = node.args[1] if len(node.args) > 1 else None
            if not (isinstance(name, ast.Constant) and isinstance(name.value, str) and not name.value.startswith("_")):
                out.append(ast.unparse(node))
        elif isinstance(node, ast.Name) and node.id in REFLECTION:
            out.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in REFLECTION:
            out.append(ast.unparse(node))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.extend(a.name for a in node.names if a.name in REFLECTION)
    return out


OPENERS = {"open_serial"}
INJECTED_OPENERS = {"opener", "_opener"}


def _open_violations(tree, module):
    """Every way module ``module`` (a file name) could open a port, outside the module allowed it: ``open_serial``
    named (called, passed or imported) or an injected ``opener`` called anywhere but ``discovery.py``; pyserial
    imported anywhere but ``transport.py``, its port list (``serial.tools``) anywhere but ``discovery.py``."""
    out = []
    for node, _functions, _cls in _walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for name in names:
                if name == "serial" and module != "transport.py":
                    out.append("import serial")
                elif name.startswith("serial.") and not (module == "discovery.py" and name.startswith("serial.tools")):
                    out.append(f"import {name}")
        if module == "discovery.py":
            continue
        if isinstance(node, ast.Name) and node.id in OPENERS:
            out.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in OPENERS:
            out.append(ast.unparse(node))
        elif isinstance(node, ast.ImportFrom) and any(a.name in OPENERS for a in node.names):
            out.append(f"from {node.module} import open_serial")
        elif isinstance(node, ast.Call) and (
                (isinstance(node.func, ast.Name) and node.func.id in INJECTED_OPENERS)
                or (isinstance(node.func, ast.Attribute) and node.func.attr in INJECTED_OPENERS)):
            out.append(ast.unparse(node.func))
    return out


def _fence_violations(source: str, module: str = "teleop.py") -> dict:
    """What each of the four rules finds in ``source`` (module ``module`` of the package, or a would-be one)."""
    tree = ast.parse(source)
    return {"writes": _write_attributes(tree), "transport": _transport_violations(tree),
            "reflection": _reflection_violations(tree), "opens": _open_violations(tree, module)}


class _RecordingTransport:
    """A transport that records every byte the leader bus hands it."""

    def __init__(self):
        self.written = []

    def write(self, data):
        self.written.append(bytes(data))

    def read_chunk(self):
        return b"", 0

    def drop_input(self):
        pass

    def waiting(self):
        return 0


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
                writes = _write_attributes(tree)
                if path == LEADER:
                    self.assertEqual(writes, [], "leader.py sends nothing itself")

    def test_one_write_inside_send_after_the_allowlist(self):
        writes = _write_attributes(_tree(LEADER_BUS))
        self.assertEqual(writes, [("_send", "self._transport.write")])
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


# Every sending attribute, by module, function and code: the board client's and the leader bus's one send each,
# the transport's own write and discovery's PROBE (on a port that answered no PING).
PORT_WRITES = sorted([
    ("board_client.py", "_send", "self._transport.write"),
    ("discovery.py", "probe_board", "transport.write"),
    ("discovery.py", "probe_board", "transport.write"),
    ("leader_bus.py", "_send", "self._transport.write"),
    ("transport.py", "write", "self.port.write"),
])
LEADER_BUS_PUBLIC = {"ping", "read", "read_u16", "sync_read", "close"}

# Would-be module code that reaches a leader's port past the leader bus, and the rules each one breaks.
BYPASSES = [
    ("review AL-R4 a: a name built at run time", """
def energise_a(link, sid):
    port = getattr(link.bus, "_" + "transport")
    getattr(port, "write")(b"packet")
""", {"writes", "reflection"}),
    ("review AL-R4 b: a local named self, an attribute not called", """
def energise_b(link, sid):
    self = link.bus
    send = self._transport.write
    send(b"packet")
""", {"writes", "transport"}),
    ("a method of a class that owns no transport", """
class Relay:
    def __init__(self, link):
        self.link = link

    def poke(self):
        self.link.bus._transport.close()
""", {"transport"}),
    ("self rebound in the owner's method", """
class LeaderBus:
    def __init__(self, transport):
        self._transport = transport

    def poke(self, other):
        self = other
        self._transport.close()
""", {"transport"}),
    ("a nested function in the owner", """
class LeaderBus:
    def __init__(self, transport):
        self._transport = transport

    def leak(self):
        def inner(self):
            return self._transport
        return inner
""", {"transport"}),
    ("another object's transport in the owner's method", """
class LeaderBus:
    def __init__(self, transport):
        self._transport = transport

    def peek(self, other):
        return other._transport
""", {"transport"}),
    ("self as a later parameter", """
class LeaderBus:
    def __init__(self, transport):
        self._transport = transport

    def poke(other, self):
        self._transport.close()
""", {"transport"}),
    ("a class that only expects a transport", """
class Mixin:
    def poke(self):
        self._transport.close()
""", {"transport"}),
    ("vars", """
def poke(bus):
    return vars(bus)
""", {"reflection"}),
    ("__dict__", """
def poke(bus):
    return bus.__dict__
""", {"reflection"}),
    ("attrgetter", """
from operator import attrgetter
""", {"reflection"}),
    ("eval", """
def poke(bus):
    eval("bus")
""", {"reflection"}),
    ("a private name by setattr", """
def poke(bus, port):
    setattr(bus, "_port", port)
""", {"reflection"}),
    ("review AL-R4b: the leader's port closed and opened again by its public name", """
import io
import shutil

from .transport import FEETECH_BAUD, open_serial


def energise_c(link, sid):
    link.bus.close()
    port = open_serial(link.device, FEETECH_BAUD).port
    body = bytes([sid, 4, 3, 40, 1])
    shutil.copyfileobj(io.BytesIO(bytes([255, 255]) + body + bytes([(~sum(body)) & 0xFF])), port)
""", {"opens"}),
    ("the transport module's open by its module", """
from . import transport


def poke(link):
    return transport.open_serial(link.device, 1_000_000)
""", {"opens"}),
    ("discovery's injected opener called elsewhere", """
def poke(opener, link):
    return opener(link.device, 1_000_000)
""", {"opens"}),
    ("pyserial opened directly", """
import serial


def poke(link):
    return serial.Serial(link.device)
""", {"opens"}),
]


class NothingElseReachesTheLeadersPort(unittest.TestCase):
    def test_the_link_carries_the_bus_alone(self):
        self.assertEqual(D.LeaderLink._fields, ("device", "bus"))

    def test_the_bus_shows_its_reads_and_close_only(self):
        bus = lb.LeaderBus(_RecordingTransport())
        self.assertEqual({name for name in dir(bus) if not name.startswith("_")}, LEADER_BUS_PUBLIC)

    def test_every_port_write_of_the_package_is_a_named_send(self):
        found = []
        for path in _package_modules():
            for function, code in _write_attributes(_tree(path)):
                found.append((os.path.basename(path), function, code))
        self.assertEqual(sorted(found), PORT_WRITES)

    def test_a_private_transport_is_used_by_its_owner_alone(self):
        for path in _package_modules():
            with self.subTest(os.path.basename(path)):
                self.assertEqual(_transport_violations(_tree(path)), [])

    def test_no_reflection_reaches_past_the_fence(self):
        for path in _package_modules():
            with self.subTest(os.path.basename(path)):
                self.assertEqual(_reflection_violations(_tree(path)), [])

    def test_only_discovery_opens_a_port(self):
        for path in _package_modules():
            with self.subTest(os.path.basename(path)):
                self.assertEqual(_open_violations(_tree(path), os.path.basename(path)), [])
        discovery = _tree(os.path.join(PACKAGE, "discovery.py"))
        names = [node.id for node, _f, _c in _walk(discovery) if isinstance(node, ast.Name)]
        self.assertIn("open_serial", names, "discovery does open ports: the rule is not vacuous")

    def test_the_bypasses_of_the_review_are_caught(self):
        # AL-R4 and AL-R4b wrote such code into a module of the package and switched leader servos on; each now
        # breaks a rule.
        for name, source, rules in BYPASSES:
            with self.subTest(name):
                found = _fence_violations(source)
                self.assertEqual({rule for rule, hits in found.items() if hits}, rules, found)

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
