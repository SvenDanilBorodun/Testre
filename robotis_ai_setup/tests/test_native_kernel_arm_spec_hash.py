# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm spec a board was built with is told at connect time (owner decision D6, spec B, B08).

``schema_hash`` covers the wire schema only; a firmware built from another ``arm_spec.py`` (windows,
speed limits, margins) would talk to an app whose conversion uses its own copy. The board therefore
sends ARM_SPEC (``arm_spec_hash u8[8]``, the first 8 bytes of a sha256 over every arm-spec constant)
right after every accepted HELLO_ACK of an arm-link session — after EVENT ``boot`` when that is sent, never
in an update-only or a refused session — and the protocol package exports the build's value and the
comparison the arm link refuses on (``arm_spec_gen.ARM_SPEC_HASH``, ``arm_spec_gen.arm_spec_matches``).
No frozen bootstrap layout changes. A board rendered and built from a changed ``arm_spec.py`` (a scratch
tree) sends another hash, which this build's helper refuses, and this build's arm link
(``edubotics_armlink.board_client``) refuses that board: ``schema_mismatch``, nothing forwarded, no command
and no heartbeat sent, so no motion is possible.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), _PROTOCOL,
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import arm_spec_gen  # noqa: E402
from test_native_kernel_scenarios import KernelCase  # noqa: E402

# One HELLO on a soft board built from the tree the script runs in: the frames after HELLO_ACK.
_CONNECT = r"""
import os, sys
root = sys.argv[1]
for p in ("native/devboard", "native/protocol", "native/firmware/host"):
    sys.path.insert(0, os.path.join(root, p))
from edubotics_devboard import softboard as S
from edubotics_boardproto import arm_spec_gen
sb = S.SoftBoard(trace=False)
try:
    sb.run_cycles(2)
    h = sb.host()
    h.hello()
    sb.run_cycles(1)
    sent = [f["arm_spec_hash"].hex() for _t, n, f, _s in sb.received() if n == "ARM_SPEC"]
    print("sent", " ".join(sent))
    print("own", arm_spec_gen.ARM_SPEC_HASH.hex())
finally:
    sb.close()
"""


# This checkout's arm link against a soft board built from the scratch tree the script runs in. The
# checkout's packages are imported first: the scratch soft board puts its own native/protocol on sys.path.
_ARMLINK = r"""
import os, sys
root, repo = sys.argv[1], sys.argv[2]
sys.path[:0] = [os.path.join(repo, "native", "protocol"), os.path.join(repo, "native", "armlink")]
from edubotics_armlink import board_client as bc
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport
from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen, frame, unpack
sys.path.insert(0, os.path.join(root, "native", "devboard"))
from edubotics_devboard import softboard as S
assert S.hostbuild.HERE == os.path.join(root, "native", "firmware", "host"), S.hostbuild.HERE

class Recorded(S.SoftBoardSerial):
    def __init__(self, sb, timeout):
        super().__init__(sb, timeout)
        self.written, self._from_host = [], frame.StreamDecoder()
    def write(self, data):
        self.written += [unpack(p)[0] for p in self._from_host.feed(bytes(data))]
        return super().write(data)

sb = S.SoftBoard(trace=False)
try:
    port, clock, forwarded = Recorded(sb, READ_TIMEOUT_S), sb.host_clock(), []
    c = bc.BoardClient(Transport(port, clock), clock=clock, on_state=forwarded.append,
                       on_health=forwarded.append, on_event=forwarded.append)
    result = c.connect()
    mode = c.submit("MODE", {"mode": G.MODE_SETPOINT})
    traj = c.submit("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                             "points": [{"t_us": 100_000, "tick": [2048, 2465, 2465, 2048, 2048, 2635]}]})
    beat = c.heartbeat()
    end = clock.monotonic_ns() + 1_000_000_000
    while clock.monotonic_ns() < end:
        c.pump()
    sent = [f["arm_spec_hash"].hex() for _t, n, f, _s in sb.received() if n == "ARM_SPEC"]
    print("connect", result.code)
    print("board", " ".join(sent))
    print("client", arm_spec_gen.ARM_SPEC_HASH.hex(), arm_spec_gen.__file__.startswith(repo))
    print("commands", mode.result.code, traj.result.code, beat)
    print("written", " ".join(port.written))
    print("forwarded", len(forwarded))
    print("link", c.link_state, c.session is None)
finally:
    sb.close()
"""


def frames_after_hello(r, since):
    return [n for _t, n, _f, _s in r.sb.received()[since:]]


class TheBoardSaysWhichArmSpec(KernelCase):
    def test_every_accepted_arm_link_session_gets_it_after_the_hello_ack(self):
        r = self.rig()
        r.cycles(2)
        since = len(r.sb.received())
        r.h.hello()
        r.cycles(1)
        names = frames_after_hello(r, since)
        self.assertEqual(names[:3], ["HELLO_ACK", "EVENT", "ARM_SPEC"], "EVENT boot stays the first frame after it")
        sent = [f for _t, n, f, _s in r.sb.received()[since:] if n == "ARM_SPEC"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["arm_spec_hash"], arm_spec_gen.ARM_SPEC_HASH)
        self.assertTrue(arm_spec_gen.arm_spec_matches(sent[0]["arm_spec_hash"]))
        # a second HELLO (no boot event any more) gets it again, right after its HELLO_ACK
        since = len(r.sb.received())
        r.h.hello(nonce=0x4242)
        r.cycles(1)
        self.assertEqual(frames_after_hello(r, since)[:2], ["HELLO_ACK", "ARM_SPEC"])

    def test_an_update_only_or_a_refused_session_gets_none(self):
        r = self.rig()
        r.cycles(2)
        since = len(r.sb.received())
        r.h.hello(host_kind=4, proto=1)  # update-only: exempt, like schema_hash
        r.cycles(1)
        self.assertNotIn("ARM_SPEC", frames_after_hello(r, since))
        since = len(r.sb.received())
        r.h.hello(nonce=0)  # refused: no session
        r.cycles(1)
        self.assertNotIn("ARM_SPEC", frames_after_hello(r, since))


class TheHashCoversTheArmSpec(unittest.TestCase):
    def test_the_app_copy_carries_the_rendered_value(self):
        self.assertEqual(arm_spec_gen.ARM_SPEC_HASH, render.arm_spec_hash(arm_spec))
        self.assertEqual(len(arm_spec_gen.ARM_SPEC_HASH), 8)
        self.assertFalse(arm_spec_gen.arm_spec_matches(bytes(8)))
        self.assertFalse(arm_spec_gen.arm_spec_matches(arm_spec_gen.ARM_SPEC_HASH[:7]))

    def test_every_constant_moves_it(self):
        base = render.arm_spec_hash(arm_spec)
        constants = render.arm_spec_constants(arm_spec)
        for name, value in constants.items():
            with self.subTest(name=name):
                changed = types.ModuleType("changed_arm_spec")
                changed.__dict__.update(constants)
                changed.__dict__[name] = ("changed", value)
                self.assertNotEqual(render.arm_spec_hash(changed), base)


class AnotherBuildIsRefused(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One scratch tree rendered from a changed ``arm_spec.py`` for both tests."""
        root = tempfile.mkdtemp(prefix="arm-spec-hash-")
        cls.addClassCleanup(shutil.rmtree, root, ignore_errors=True)
        cls.root = root
        ignore = shutil.ignore_patterns("__pycache__", "build", "*.pyc")
        for rel in ("native/protocol", "native/firmware", "native/devboard"):
            shutil.copytree(os.path.join(_REPO, rel), os.path.join(root, rel), ignore=ignore)
        for rel in reference_paths.PATHS.values():
            dest = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(reference_paths.abspath(rel), dest)
        spec = os.path.join(root, "native", "protocol", "arm_spec.py")
        with open(spec, encoding="utf-8") as fh:
            text = fh.read()
        old = "SETPOINT_V_TICKS_S = (1698, 2260, 1673, 1105, 1028, 2840)"
        if text.count(old) != 1:
            raise AssertionError(f"arm_spec.py no longer holds {old!r} once")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, "SETPOINT_V_TICKS_S = (1600, 2260, 1673, 1105, 1028, 2840)"))
        done = subprocess.run([sys.executable, os.path.join(root, "native", "protocol", "render.py")], cwd=root,
                              capture_output=True, text=True, timeout=600)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-3000:])

    def setUp(self):
        hostbuild.need_compiler(self, "a board built from another arm spec")

    def test_a_board_built_from_another_arm_spec_sends_another_hash(self):
        out = subprocess.run([sys.executable, "-c", _CONNECT, self.root], capture_output=True, text=True,
                             timeout=600)
        self.assertEqual(out.returncode, 0, out.stderr[-3000:])
        lines = dict(line.split(" ", 1) for line in out.stdout.splitlines() if " " in line)
        other = bytes.fromhex(lines["sent"].strip())
        self.assertEqual(other.hex(), lines["own"].strip(), "that build's board and its app copy agree")
        self.assertNotEqual(other, arm_spec_gen.ARM_SPEC_HASH)
        self.assertFalse(arm_spec_gen.arm_spec_matches(other), "this build's arm link refuses that board")

    def test_this_builds_arm_link_refuses_that_board_and_nothing_moves(self):
        out = subprocess.run([sys.executable, "-c", _ARMLINK, self.root, _REPO], capture_output=True, text=True,
                             timeout=600)
        self.assertEqual(out.returncode, 0, out.stderr[-3000:])
        lines = dict(line.split(" ", 1) for line in out.stdout.splitlines() if " " in line)
        self.assertNotEqual(bytes.fromhex(lines["board"].strip()), arm_spec_gen.ARM_SPEC_HASH,
                            "the board is really the other build")
        self.assertEqual(lines["client"].split(), [arm_spec_gen.ARM_SPEC_HASH.hex(), "True"],
                         "the client is really this checkout's")
        self.assertEqual(lines["connect"].strip(), "schema_mismatch")
        self.assertEqual(lines["commands"].split(), ["busy", "busy", "False"])
        self.assertEqual(lines["written"].split(), ["PROBE", "HELLO"], "no command and no heartbeat reach it")
        self.assertEqual(lines["forwarded"].strip(), "0")
        self.assertEqual(lines["link"].split(), ["lost", "True"])


class NoFrozenLayoutMoves(unittest.TestCase):
    def test_arm_spec_is_not_a_bootstrap_message(self):
        data = render.load()
        message = next(m for m in data["messages"] if m["name"] == "ARM_SPEC")
        self.assertEqual((message["dir"], message["frozen"]), ("B2H", "B18"))
        self.assertNotIn("ARM_SPEC", [m["name"] for m in render.bootstrap_layout(data)["messages"]])


if __name__ == "__main__":
    unittest.main()
