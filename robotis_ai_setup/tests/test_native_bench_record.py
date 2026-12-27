# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench records and sign-offs (spec B, B02 acceptance 5; appendix proofs §1): every record is validated
against ``schema/bench-record-1.json`` before anything is written, a record with a missing raw-file hash is
refused, a refused record leaves nothing behind, and every committed record and sign-off validates.
"""

from __future__ import annotations

import ast
import glob
import json
import os
import shutil
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
if _BENCH not in sys.path:
    sys.path.insert(0, _BENCH)

from lib import record, records  # noqa: E402

SCRIPT = os.path.join(_BENCH, "rg_h1_hold_home.py")
RIG = {"arm_serial": "V1-TEST", "arm_role": "follower", "board": "adapter", "supply": "12 V 10 A, XT60, 15 A",
       "pc": {"model": "test", "os_build": "test", "cpu": "test", "ram_gb": 8, "power": "mains"},
       "camera_mounted": "none"}


def _write(tmp, **overrides):
    kwargs = dict(started_at="2026-12-11T10:00:00Z", rig=RIG, firmware=None, parameters={"hold_s": 1.0},
                  summary={"x": 1}, proposed_bar={"current_ma_max": 1500.0}, verdict="pass",
                  raw_tables={"hold": (["t_s", "sid"], [[0.0, 3], [1.0, 3]])}, records_dir=tmp)
    kwargs.update(overrides)
    return record.write_record("RG-H1", SCRIPT, **kwargs)


class WriterValidatesBeforeWriting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="records_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_valid_record(self):
        folder = _write(self.tmp)
        self.assertEqual(os.path.basename(folder), "RG-H1-20261211-1")
        self.assertEqual(record.verify_record_folder(folder), [])
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["script"], "native/bench/rg_h1_hold_home.py")
        self.assertEqual(doc["raw_files"][0]["path"], "raw/hold.csv.gz")
        self.assertEqual(os.path.basename(_write(self.tmp)), "RG-H1-20261211-2", "the next free number")

    def assert_no_record_but_the_data_kept(self, refusals):
        """No record folder; one ``_refused/`` folder per refusal, holding the data and the reasons."""
        self.assertEqual(os.listdir(self.tmp), [record.REFUSED_DIR])
        kept = sorted(os.listdir(os.path.join(self.tmp, record.REFUSED_DIR)))
        self.assertEqual(len(kept), refusals)
        for name in kept:
            folder = os.path.join(self.tmp, record.REFUSED_DIR, name)
            self.assertEqual(sorted(os.listdir(folder)), ["problems.txt", "raw", record.REFUSED_RECORD])
        return [os.path.join(self.tmp, record.REFUSED_DIR, name) for name in kept]

    def test_an_invalid_record_is_refused_and_its_data_kept(self):
        bad = [dict(verdict="maybe"), dict(rig=dict(RIG, board="hat_b")), dict(started_at="2026-12-11 10:00"),
               dict(firmware={"variant": "prod", "build_number": -1, "sha256": ""}),
               dict(rig=dict(RIG, pc=dict(RIG["pc"], extra=1))), dict(summary=[1, 2])]
        for overrides in bad:
            with self.subTest(overrides=overrides):
                with self.assertRaises(record.RecordRefused) as ctx:
                    _write(self.tmp, **overrides)
                self.assertIn("its data is kept in", str(ctx.exception))
        for folder in self.assert_no_record_but_the_data_kept(len(bad)):
            self.assertEqual(os.listdir(os.path.join(folder, "raw")), ["hold.csv.gz"])

    def test_the_preflight_refuses_what_is_known_at_the_start(self):
        ok = dict(started_at="2026-12-11T10:00:00Z", rig=RIG, parameters={"hold_s": 1.0})
        record.preflight("RG-H1", SCRIPT, **ok)
        for overrides in (dict(rig=dict(RIG, pc=dict(RIG["pc"], ram_gb=-1))), dict(started_at="today"),
                          dict(rig=dict(RIG, board="hat_b")), dict(parameters=[1])):
            with self.subTest(overrides=overrides):
                with self.assertRaises(record.RecordRefused):
                    record.preflight("RG-H1", SCRIPT, **dict(ok, **overrides))
        with self.assertRaises(record.RecordRefused):
            record.preflight("B2a", SCRIPT, **ok)
        self.assertEqual(os.listdir(self.tmp), [], "the preflight writes nothing")

    def test_a_missing_raw_file_hash_is_refused(self):
        folder = _write(self.tmp)
        path = os.path.join(folder, "record.json")
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        del doc["raw_files"][0]["sha256"]
        self.assertIn("$.raw_files[0]: missing 'sha256'", record.record_problems(doc))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        self.assertIn("$.raw_files[0]: missing 'sha256'", record.verify_record_folder(folder))

    def test_a_raw_file_name_outside_the_pattern_is_refused(self):
        with self.assertRaises(record.RecordRefused):
            _write(self.tmp, raw_blobs={"../escape.csv.gz": b""})
        (folder,) = self.assert_no_record_but_the_data_kept(1)
        self.assertEqual(sorted(os.listdir(os.path.join(folder, "raw"))), ["escape.csv.gz", "hold.csv.gz"],
                         "kept inside its folder, the name made safe")

    def test_more_than_5_mb_of_raw_data_is_refused(self):
        with self.assertRaises(record.RecordRefused):
            _write(self.tmp, raw_blobs={"big.bin": os.urandom(record.MAX_RAW_BYTES + 1)})
        (folder,) = self.assert_no_record_but_the_data_kept(1)
        self.assertEqual(sorted(os.listdir(os.path.join(folder, "raw"))), ["big.bin", "hold.csv.gz"])

    def test_a_script_outside_the_bench_is_refused(self):
        with self.assertRaises(record.RecordRefused):
            record.write_record("RG-H1", os.path.join(_REPO, "native", "protocol", "render.py"),
                                started_at="2026-12-11T10:00:00Z", rig=RIG, firmware=None, parameters={},
                                summary={}, proposed_bar={}, verdict="no_bar", records_dir=self.tmp)


class TheFolderIsVerified(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="records_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.folder = _write(self.tmp)

    def test_a_changed_raw_file(self):
        with open(os.path.join(self.folder, "raw", "hold.csv.gz"), "ab") as fh:
            fh.write(b"x")
        self.assertTrue(any("hash or size" in p for p in record.verify_record_folder(self.folder)))

    def test_an_unlisted_raw_file(self):
        with open(os.path.join(self.folder, "raw", "extra.csv.gz"), "wb") as fh:
            fh.write(b"")
        self.assertIn("raw/extra.csv.gz is not listed", record.verify_record_folder(self.folder))

    def test_an_id_that_names_another_gate_or_day(self):
        path = os.path.join(self.folder, "record.json")
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        for field, value in (("gate", "B7"), ("started_at", "2026-12-12T10:00:00Z")):
            with self.subTest(field=field):
                bad = dict(doc, **{field: value})
                self.assertTrue(record.record_problems(bad))


class TheValidator(unittest.TestCase):
    def test_a_schema_keyword_it_does_not_implement_is_refused(self):
        tmp = tempfile.mkdtemp(prefix="schema_")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "s.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"type": "object", "properties": {"a": {"type": "string", "maxLength": 3}}}, fh)
        with self.assertRaises(ValueError):
            record.load_schema(path)

    def test_the_two_schemas_load(self):
        self.assertEqual(record.load_schema(record.RECORD_SCHEMA)["$id"], record.SCHEMA_ID)
        record.load_schema(record.SIGNOFF_SCHEMA)

    def test_a_signoff(self):
        good = {"gate": "RG-H1", "record_ids": ["RG-H1-20261211-1"], "decision": "approved",
                "bars": {"current_ma_max": 1500}, "owner_text": "Approved as proposed.", "date": "2026-12-12"}
        self.assertEqual(record.validate_signoff(good), [])
        for bad in (dict(good, decision="ok"), dict(good, owner_text=""), dict(good, record_ids=["x"]),
                    {k: v for k, v in good.items() if k != "owner_text"}):
            self.assertTrue(record.validate_signoff(bad))

    def test_no_approval_rests_on_what_was_not_measured(self):
        """An approval names records. One with a case that was held up three times carries it only beside another that measured that very case."""
        def doc(name, not_measured=()):
            return {"record_id": name, "summary": {"cases": {c: {"failures": []} for c in ("a", "b")}, "not_run": dict.fromkeys(not_measured, "NOT MEASURED (3 of 3 tries)"),
                                                   "not_measured": list(not_measured)}}
        docs = [doc("B5-20270101-1", ["b"]), doc("B5-20270101-2", ["a"]), doc("B5-20270101-3", ["b"])]
        for ids, wrong in ((["B5-20270101-1"], ["B5-20270101-1: b was NOT MEASURED"]), (["B5-20270101-1", "B5-20270101-2"], []),
                           (["B5-20270101-1", "B5-20270101-3"], ["B5-20270101-1: b was NOT MEASURED", "B5-20270101-3: b was NOT MEASURED"]),
                           (["B5-20270101-9"], ["B5-20270101-9: there is no such record"])):
            self.assertEqual(records.signoff_problems({"decision": "approved", "record_ids": ids}, docs), wrong)
        self.assertEqual(records.signoff_problems({"decision": "rejected", "record_ids": ["B5-20270101-1"]}, docs), [])


class EveryScriptValidatesItsOutput(unittest.TestCase):
    """Every bench script that writes a record does it through ``lib/record.py`` (``record.write_record``, or
    ``hat_link.write_record``, its alias): never by hand."""

    def test_no_script_writes_record_json_itself(self):
        writers = []
        for path in glob.glob(os.path.join(_BENCH, "**", "*.py"), recursive=True):
            if os.path.basename(os.path.dirname(path)) == "lib" and path.endswith("record.py"):
                continue
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            tree = ast.parse(text)
            consts = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            if "record.json" in consts:
                writers.append(os.path.relpath(path, _REPO))
            calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Attribute)}
            if "write_record" in calls:
                self.assertTrue("record" in text and ("from lib import" in text or "from . import record" in text),
                                path)
        self.assertEqual(writers, [], "a record is written only by lib/record.py")


class CommittedRecordsAndSignoffs(unittest.TestCase):
    def test_every_committed_record_validates(self):
        folders = [os.path.dirname(p) for p in glob.glob(os.path.join(record.RECORDS_DIR, "*", "*", "record.json"))]
        for folder in folders:
            with self.subTest(record=os.path.relpath(folder, _REPO)):
                self.assertEqual(record.verify_record_folder(folder), [])

    def test_every_committed_signoff_validates(self):
        for path in glob.glob(os.path.join(record.SIGNOFFS_DIR, "*.json")):
            with self.subTest(signoff=os.path.basename(path)):
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                self.assertEqual(record.validate_signoff(doc), [])
                self.assertEqual(records.signoff_problems(doc, records.load(None)), [])


if __name__ == "__main__":
    unittest.main()
