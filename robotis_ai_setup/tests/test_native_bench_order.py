# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which record is the newest is what its own words say, never where a file system lists it (spec B, B17).

``os.listdir`` promises no order. A Mac tells names sorted, Linux by a hash of them: a program that takes „the first" would read one record
on one computer and another on the next. Here the same folder is read with its names told in order, backwards and shuffled, and everything
the bench says of it has to be the same. The folder holds what a sorted list gets wrong as well: number 12 after number 9, and a number that
was given a second time.
"""

from __future__ import annotations

import ast
import glob
import os
import random
import shutil
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_native_bench_sitting as sittings  # noqa: E402 - first: it puts the packages on the path

import b12_teleop_lag_v1 as b12  # noqa: E402
import decisions  # noqa: E402
import proposed_values as values  # noqa: E402
import sitting  # noqa: E402
import x5_stops as x5  # noqa: E402
from lib import record, records, trial  # noqa: E402

ARM = "V1-TEST"
ORDERS = ["sorted", "backwards", *range(1, 7)]


def told(order):
    """``os.listdir`` with its names in this order."""
    real = os.listdir

    def listdir(path="."):
        names = sorted(real(path))
        if order == "backwards":
            names.reverse()
        elif order != "sorted":
            random.Random(f"{order} {path}").shuffle(names)
        return names
    return mock.patch.object(os, "listdir", listdir)


class AListingHasNoOrder(sittings.SittingCase):
    def at(self, second):
        return f"2026-12-24T08:{second // 60:02d}:{second % 60:02d}Z"

    def ratio(self, second, ratio, gate="VR16", **more):
        return self.write(gate, {"ratio": ratio}, started_at=self.at(second), **more)

    def folder(self):
        """A week's worth of what lies in a records folder."""
        for n in range(12):                                   # VR16-…-1 to -12: a list of names ends with -9
            self.ratio(n, 0.90 + n / 1000, verdict="pass")
        shutil.rmtree(os.path.join(self.records_dir, "VR16-20261224-3"))
        self.newest = self.ratio(40, 0.5, verdict="fail")      # it gets the free number 3
        self.write("C0", {"arm_g": 940.0, "falls_and_payloads": True}, started_at=self.at(41))
        self.write("C0", {"arm_g": 1240.0, "falls_and_payloads": False}, started_at="2026-12-25T07:00:00Z")
        for n, p in enumerate((16, 32, 32, 30)):               # each other than the one before is a change of the arm
            self.write("B9", {"servos": {str(k): {"p_coefficient": p, "maximum_acceleration": 254} for k in range(1, 7)}}, {"servos": "arm"}, "no_bar",
                       started_at=self.at(50 + n))
        for n, lag in enumerate((70.0, 62.0)):
            self.write("OMX-LAG", {"median_over_joints_ms": lag}, arm="OMX-1", started_at=self.at(60 + n))
        for n, name in enumerate(["first", "second", "third"]):
            trial.write({"schema": trial.SCHEMA, "trial": "p16", "opened_at": self.at(70 + 10 * n), "restore_began_at": self.at(75 + 10 * n),
                         "found_at_restore": {"1": 32 if name == "second" else 16}}, f"p16-{name}.json", self.records_dir)
            self.write("X2", {"loops": {}}, {"trial": "p16"}, "no_bar", started_at=self.at(72 + 10 * n), image="v-bench-254")
        broken = self.ratio(39, 0.8)
        with open(os.path.join(broken, "raw", "unlisted.csv"), "w", encoding="utf-8") as fh:
            fh.write("x")
        os.makedirs(os.path.join(self.records_dir, "_refused", "VR16-20261224-99"))
        os.makedirs(os.path.join(self.records_dir, ".VR16-20261224-98.partial"))

    def everything(self):
        """All the bench says of the folder."""
        docs = records.load(self.records_dir)
        said = {"load": [(d["record_id"], d["started_at"], d["older"]) for d in docs], "damaged": records.damaged(self.records_dir),
                "values": values.lines(values.propose(docs, ARM)), "omx": b12.baseline(docs)["record_id"],
                "trials": sorted(n["opened_at"] for n in trial.closed(self.records_dir))}
        for number in sitting.SITTINGS:
            said[f"sitting {number}"] = sitting.overview(number, docs, self.rig)
        for name, draft in decisions.DRAFTS.items():
            said[name] = draft(docs, ARM)
        return docs, said

    def test_the_same_folder_says_the_same(self):
        self.folder()
        with told("sorted"):
            docs, expected = self.everything()
        # and what it says is right, by when each run began
        self.assertEqual(records.of(docs, "VR16", ARM, older=True)[-1]["folder"], self.newest, "not VR16-20261224-9, nor the highest number")
        self.assertEqual([d["started_at"] for d in docs], sorted(d["started_at"] for d in docs))
        self.assertEqual((expected["omx"], docs[-1]["gate"]), ("OMX-LAG-20261224-2", "C0"))
        self.assertEqual([d["started_at"] for d in docs if d["gate"] == "X2"], [self.at(72), self.at(92)], "the trial whose value was gone does not count")
        self.assertIn("its registers are other ones", next(d["older"] for d in docs if d["gate"] == "VR16"))
        self.assertEqual(len(expected["damaged"]), 1)
        for order in ORDERS[1:]:
            with self.subTest(names=order), told(order):
                _docs, said = self.everything()
                for what in expected:
                    self.assertEqual(said[what], expected[what], what)

    def test_runs_that_ended_without_a_word(self):
        """Two dead programs, one saved eleven times: its last save is 10, which a list of names puts before 9."""
        def leave():
            for gate, saves in (("X9", 11), ("X10", 1)):
                keeper = record.Keeper(gate, sitting.__file__, started_at=self.at(5), rig=record.rig(sittings.argparse.Namespace(
                    arm_serial=ARM, supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains")), firmware=None, parameters={}, proposed_bar={},
                    records_dir=self.records_dir)
                for n in range(saves):
                    with mock.patch.object(record.shutil, "rmtree"):            # the power went before the older one was gone
                        keeper.save({"cases": {str(k): {} for k in range(n + 1)}}, {})
                keeper.alive.close()
        for order in ORDERS:
            with self.subTest(names=order), told(order):
                leave()
                record.adopt_open(self.records_dir)
                found = {d["gate"]: len(d["summary"]["cases"]) for d in records.load(self.records_dir)}
                self.assertEqual(found, {"X9": 11, "X10": 1})
                for name in os.listdir(self.records_dir):
                    shutil.rmtree(os.path.join(self.records_dir, name))

    def test_the_fastest_stop_is_the_fastest_one(self):
        """Whatever order the cases were run or written in."""
        cases = {f"{joint}:{speed}": {"claw_ran_on_cm": joint + 2.0 * speed, "claw_from_the_axis_cm": 34.0, "went_on_degrees": 5.0, "speed_rad_s": float(speed),
                                      "computed_cm": [7.0, 17.0], "computed_today_cm": [23.0, 32.0]} for joint in (1, 2, 3) for speed in (1, 2, 3)}
        expected = x5.his_to_decide(cases)
        self.assertEqual(sum("stopped from 3 rad/s" in line for line in expected), 3)
        for seed in range(6):
            mixed = list(cases.items())
            random.Random(seed).shuffle(mixed)
            self.assertEqual(x5.his_to_decide(dict(mixed)), expected)


# ── nobody takes „the first" of a listing ───────────────────────────────────
LISTINGS = {"listdir", "scandir", "glob", "iglob", "rglob", "iterdir", "walk"}


def picks(source):
    """[(line, what)]: a listing whose place decides something: indexed or handed to ``next`` before anything has put it in an order."""
    tree = ast.parse(source)

    def listing(node):
        return isinstance(node, ast.Call) and (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")) in LISTINGS

    def unordered(node):
        """Is the value of this expression a listing in the file system's order, filtered or not?"""
        if isinstance(node, (ast.ListComp, ast.GeneratorExp)):
            return unordered(node.generators[0].iter)
        if isinstance(node, ast.IfExp):
            return unordered(node.body) or unordered(node.orelse)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("list", "tuple", "iter", "reversed", "enumerate"):
            return any(unordered(a) for a in node.args)
        return listing(node) and node.func is not None and not (isinstance(node.func, ast.Attribute) and node.func.attr == "walk" and getattr(node.func.value, "id", "") == "ast")
    out = []
    for scope in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Module))]:
        names = {t.id for n in ast.walk(scope) if isinstance(n, ast.Assign) and unordered(n.value) for t in n.targets if isinstance(t, ast.Name)}
        for node in ast.walk(scope):
            taken = node.value if isinstance(node, ast.Subscript) else node.args[0] if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "next" and node.args \
                else node.func.value if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "pop" else None
            if taken is not None and (unordered(taken) or isinstance(taken, ast.Name) and taken.id in names):
                out.append((node.lineno, ast.unparse(node)))
    return sorted(set(out))


class NobodyTakesTheFirstOfAListing(unittest.TestCase):
    def test_the_programs_and_their_tests(self):
        root = os.path.join(HERE, "..", "..", "native", "bench")
        files = glob.glob(os.path.join(root, "**", "*.py"), recursive=True) + glob.glob(os.path.join(HERE, "*native_bench*.py")) + \
            [os.path.join(HERE, f"test_native_{name}.py") for name in ("hat_a_bench", "unmeasured", "provision_limp_bench")]
        self.assertGreater(len(files), 80)
        for path in files:
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(picks(fh.read()), [], os.path.basename(path))

    def test_every_listing_of_a_program_is_put_in_an_order_where_it_is_read(self):
        """Not only taken from: a loop over names is an order too, of what is printed, adopted or numbered."""
        root, seen = os.path.join(HERE, "..", "..", "native", "bench"), 0
        for path in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            above = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in LISTINGS and getattr(node.func.value, "id", "") != "ast":
                    seen, up = seen + 1, node
                    while up in above and not isinstance(up, ast.stmt) and not (isinstance(up, ast.Call) and getattr(up.func, "id", "") == "sorted"):
                        up = above[up]
                    self.assertFalse(isinstance(up, ast.stmt), f"{os.path.basename(path)}:{node.lineno}: {ast.unparse(node)} in the file system's order")
        self.assertGreaterEqual(seen, 7)

    def test_the_fence_sees_them(self):
        for text in ("x = os.listdir(d)[0]", "next(Path(d).rglob('*'))", "a = [n for n in os.listdir(d) if n]\nb = a[-1]", "os.path.join(d, glob.glob(p)[0])",
                     "f = os.listdir(d) if d else []\nf[0]", "names = os.listdir(d)\nnames.pop()"):
            with self.subTest(text=text):
                self.assertEqual(len(picks(text)), 1)
        for text in ("sorted(os.listdir(d))[0]", "(x,) = os.listdir(d)", "a = sorted(n for n in os.listdir(d))\na[-1]", "len(os.listdir(d))", "for n in os.listdir(d): rm(n)"):
            with self.subTest(text=text):
                self.assertEqual(picks(text), [])


if __name__ == "__main__":
    unittest.main()
