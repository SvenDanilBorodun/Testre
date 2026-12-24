# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench records and owner sign-offs (spec B, B02; appendix proofs §1): the writer and its validator.

A record is ``native/bench/records/<phase>/<record_id>/record.json`` plus its ``raw/`` files (gzip CSV, ≤ 5 MB
a run); its shape is ``native/bench/schema/bench-record-1.json``. ``write_record`` builds the whole record in
a hidden folder beside its destination, hashes every raw file it wrote, validates the record against the
schema and the rules the schema cannot say (the id names the gate and the start date, every raw file is
listed once with its true hash and size, at most 5 MB of raw data), and only then renames the folder into
place: an invalid record is refused and no record is written, while its data is kept under ``_refused/``
beside the records so a long session is never lost. A disk that takes no more (``OSError``) sends the record to the
computer's temporary folder, and the message says so. ``preflight`` validates what a script knows before it
starts (the rig, the parameters, room on the disk), so a typo stops it before the arm moves. ``verify_record_folder``
re-checks a committed record; ``validate_signoff`` checks a sign-off file against ``schema/signoff-1.json``.

``Keeper`` is for what no handler sees: a closed window, a dead battery. A long run saves its record under ``_open/``
after every case; ``adopt_open`` turns what a dead program left there into a record of its own.

The validator implements exactly the JSON-Schema keywords the two schema files use and refuses a schema that
uses any other, so a keyword can never be silently ignored. Stdlib only.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime
import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading

BENCH = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPO = os.path.dirname(os.path.dirname(BENCH))
SCHEMA_DIR = os.path.join(BENCH, "schema")
RECORD_SCHEMA = os.path.join(SCHEMA_DIR, "bench-record-1.json")
SIGNOFF_SCHEMA = os.path.join(SCHEMA_DIR, "signoff-1.json")
RECORDS_DIR = os.path.join(BENCH, "records")
SIGNOFFS_DIR = os.path.join(BENCH, "signoffs")
SCHEMA_ID = "edubotics-bench-record/1"
MAX_RAW_BYTES = 5 * 1024 * 1024
REFUSED_DIR = "_refused"            # beside the records: the data of a refused record, never a record itself
REFUSED_RECORD = "refused-record.json"
ALIVE = "alive"
OPEN_DIR = "_open"                  # beside the records: the record so far of a run that has not ended
MIN_FREE_BYTES = 200 * 1024 * 1024  # a day's records are far less; a disk this full is about to refuse one
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]")

_KEYWORDS = {"$schema", "$id", "title", "type", "required", "additionalProperties", "properties", "enum",
             "pattern", "items", "minimum"}
_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


class RecordRefused(ValueError):
    """A record (or a sign-off) that does not satisfy its schema or the writer's rules."""


class DiskRefused(OSError):
    """No disk of this computer took the record: it exists only in the program that raised this."""


def _check_schema(schema, where="$"):
    unknown = set(schema) - _KEYWORDS
    if unknown:
        raise ValueError(f"{where}: the validator does not implement {sorted(unknown)}")
    for sub in (schema.get("properties") or {}).values():
        _check_schema(sub, where + ".properties")
    if isinstance(schema.get("items"), dict):
        _check_schema(schema["items"], where + ".items")


def load_schema(path):
    with open(path, encoding="utf-8") as fh:
        schema = json.load(fh)
    _check_schema(schema)
    return schema


def validate(value, schema, where="$"):
    """The list of problems of ``value`` against ``schema`` (empty when it conforms)."""
    problems = []
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(_TYPES[t](value) for t in types):
            return [f"{where}: {type(value).__name__} is not {'|'.join(types)}"]
        if value is None:
            return []
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{where}: {value!r} is not one of {schema['enum']}")
    if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
        problems.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if "minimum" in schema and isinstance(value, (int, float)) and value < schema["minimum"]:
        problems.append(f"{where}: {value} is below {schema['minimum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                problems.append(f"{where}: missing {key!r}")
        if schema.get("additionalProperties") is False:
            problems += [f"{where}: unexpected {key!r}" for key in value if key not in props]
        for key, sub in props.items():
            if key in value:
                problems += validate(value[key], sub, f"{where}.{key}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            problems += validate(item, schema["items"], f"{where}[{i}]")
    return problems


def record_problems(doc):
    """Every problem of a record document: the schema, then the rules the schema cannot say."""
    problems = validate(doc, load_schema(RECORD_SCHEMA))
    if problems:
        return problems
    day = doc["started_at"][:10].replace("-", "")
    if not re.fullmatch(re.escape(doc["gate"]) + "-" + day + r"-[1-9][0-9]*", doc["record_id"]):
        problems.append(f"record_id {doc['record_id']!r} does not name gate {doc['gate']} and start day {day}")
    paths = [f["path"] for f in doc["raw_files"]]
    if len(paths) != len(set(paths)):
        problems.append("a raw file is listed twice")
    total = sum(f["bytes"] for f in doc["raw_files"])
    if total > MAX_RAW_BYTES:
        problems.append(f"{total} bytes of raw data, more than {MAX_RAW_BYTES}")
    return problems


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    with open(path, "rb") as fh:
        return sha256_bytes(fh.read())


def csv_gz(header, rows):
    """A gzip CSV (UTF-8, a header row, ``\\n`` line ends, a fixed gzip time so equal data hashes equal)."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return gzip.compress(text.getvalue().encode("utf-8"), mtime=0)


def repo_commit():
    try:
        out = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    commit = out.stdout.strip()
    return commit if re.fullmatch(r"[0-9a-f]{40}", commit) else "unknown"


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def script_relpath(script_path):
    rel = os.path.relpath(os.path.abspath(script_path), REPO).replace(os.sep, "/")
    if not rel.startswith("native/bench/"):
        raise RecordRefused(f"{rel}: a record is written by a bench script under native/bench/")
    return rel


def _document(record_id, gate, script_path, started_at, rig, firmware, parameters, files, summary, proposed_bar,
              verdict, notes):
    with open(script_path, "rb") as fh:
        script_sha = sha256_bytes(fh.read())
    return {
        "schema": SCHEMA_ID, "record_id": record_id, "gate": gate, "script": script_relpath(script_path),
        "script_sha256": script_sha, "repo_commit": repo_commit(), "started_at": started_at, "operator": "owner",
        "rig": rig, "firmware": firmware, "parameters": parameters,
        "raw_files": [{"path": f"raw/{name}", "sha256": sha256_bytes(data), "bytes": len(data)}
                      for name, data in files.items()],
        "summary": summary, "proposed_bar": proposed_bar, "verdict_by_script": verdict, "notes": notes,
    }


def phase_dir(records_dir=None, phase="phase1"):
    return records_dir or os.path.join(RECORDS_DIR, phase)


def preflight(gate, script_path, *, started_at, rig, firmware=None, parameters, notes="", records_dir=None):
    """The record's fields a script knows before it starts (the gate, the rig, the firmware, the parameters,
    the notes) and room for it on the disk, checked BEFORE the session, so a typo on the command line stops the script
    at once and not after a two-hour hold. Raises ``RecordRefused``."""
    here = phase_dir(records_dir)
    while not os.path.isdir(here):
        here = os.path.dirname(here)
    free = shutil.disk_usage(here).free
    if free < MIN_FREE_BYTES:
        raise RecordRefused(f"only {free // 2**20} MB are free on the disk of {here}: make room first, {MIN_FREE_BYTES // 2**20} MB "
                            "are needed for the records")
    doc = _document(f"{gate}-{started_at[:10].replace('-', '')}-1", gate, script_path, started_at, rig, firmware,
                    parameters, {}, {}, {}, "no_bar", notes)
    problems = record_problems(json.loads(json.dumps(doc)))
    if problems:
        raise RecordRefused("; ".join(problems))


def _keep_refused(root, record_id, doc, files, problems):
    """A refused record's data, kept: ``<root>/_refused/<record_id>-<UTC time>/`` with ``refused-record.json``,
    ``problems.txt`` and its raw files (names made safe). It is no record — fix the cause and tell the build
    session; never commit it as one. Returns the folder."""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = os.path.join(root, REFUSED_DIR, f"{_SAFE_NAME.sub('_', record_id)}-{stamp}")
    os.makedirs(os.path.join(folder, "raw"))
    for name, data in files.items():
        with open(os.path.join(folder, "raw", _SAFE_NAME.sub("_", os.path.basename(name)) or "unnamed"), "wb") as fh:
            fh.write(data)
    with open(os.path.join(folder, REFUSED_RECORD), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True, default=repr)
        fh.write("\n")
    with open(os.path.join(folder, "problems.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(problems) + "\n")
    return folder


def _files(raw_tables, raw_blobs):
    """``({name: bytes}, [names given twice])`` of a record's raw files."""
    files = {f"{name}.csv.gz": csv_gz(header, rows) for name, (header, rows) in (raw_tables or {}).items()}
    twice = [name for name in (raw_blobs or {}) if name in files]
    for name, data in (raw_blobs or {}).items():
        files.setdefault(name, bytes(data))
    return files, twice


def _write_folder(folder, doc, files):
    """The record's folder, whole or not at all: built beside its place and renamed into it, its bytes on the disk."""
    staging = os.path.join(os.path.dirname(folder), f".{os.path.basename(folder)}.partial")
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(os.path.join(staging, "raw"))
    try:
        for name, data in files.items():
            with open(os.path.join(staging, "raw", name), "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        with open(os.path.join(staging, "record.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.rename(staging, folder)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return folder


def _next_id(root, gate, started_at):
    day = started_at[:10].replace("-", "")
    n = 1
    while os.path.exists(os.path.join(root, f"{gate}-{day}-{n}")):
        n += 1
    return f"{gate}-{day}-{n}"


def _room_made(ask, exc):
    try:
        return ask(f"THE DISK REFUSES THE RECORD ({exc}). Make room on it (delete something big), then press Enter; "
                   "n or Ctrl+C gives up ").strip().lower()[:1] != "n"
    except (EOFError, KeyboardInterrupt):         # nobody there to make room, or he will not
        return False


def write_record(gate, script_path, *, started_at, rig, firmware, parameters, summary, proposed_bar, verdict,
                 raw_tables=None, raw_blobs=None, notes="", phase="phase1", records_dir=None, ask=None):
    """Writes ``<records>/<phase>/<record_id>/`` (``record.json`` and ``raw/``): ``raw_tables`` ``{name: (header,
    rows)}`` become ``raw/<name>.csv.gz``, ``raw_blobs`` ``{file name: bytes}`` are stored as they are. The
    record is validated before the folder appears; an invalid one raises ``RecordRefused`` and writes no
    record — its data is kept beside the records (``_keep_refused``) and the message names that folder. When the
    disk refuses it, ``ask`` (the operator's questions) has room made and it is tried again; without room the record goes to
    the computer's temporary folder, and ``RecordRefused`` says where. Returns the folder."""
    root = phase_dir(records_dir, phase)
    record_id = _next_id(root, gate, started_at)
    files, twice = _files(raw_tables, raw_blobs)
    doc = _document(record_id, gate, script_path, started_at, rig, firmware, parameters, files, summary,
                    proposed_bar, verdict, notes)
    try:
        problems = [f"raw file {name} given twice" for name in twice] + record_problems(json.loads(json.dumps(doc)))
    except (TypeError, ValueError) as exc:          # a value JSON cannot carry
        problems = [f"not JSON: {exc}"]
    if problems:
        kept = _keep_refused(root, record_id, doc, files, problems)
        raise RecordRefused("; ".join(problems) + f" — no record written; its data is kept in {kept}")
    while True:
        try:
            os.makedirs(root, exist_ok=True)
            folder = _write_folder(os.path.join(root, record_id), doc, files)
            break
        except OSError as exc:
            if ask is not None and _room_made(ask, exc):
                continue
            try:
                elsewhere = os.path.join(tempfile.mkdtemp(prefix="edubotics-bench-"), record_id)
                _write_folder(elsewhere, doc, files)
            except OSError as again:
                raise DiskRefused(f"no disk takes the record of {gate}: {again}") from exc
            raise RecordRefused(f"the disk refused the record ({exc}). It is whole in {elsewhere}: make room, then move "
                                f"that folder into {root}") from exc
    problems = verify_record_folder(folder)
    if problems:
        raise RecordRefused("; ".join(problems))
    return folder


# ── a run that ends without a word ────────────────────────────────────────────
def _hold(path):
    """An open file nobody else can take while this process lives (Windows and POSIX alike), or None when somebody has it."""
    fh = open(path, "a+b")                                     # noqa: SIM115 - held for the run's life
    try:
        if os.name == "nt":
            import msvcrt  # noqa: PLC0415
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


class Keeper:
    """The record so far of a long run, saved under ``_open/<gate>-<begin>/`` after every case, each time whole. A program that
    ends itself writes its record and calls ``done``; one that was ended (the window closed, the battery flat) leaves it
    for ``adopt_open``. A disk that refuses is told once and never ends the run."""

    def __init__(self, gate, script_path, *, started_at, rig, firmware, parameters, proposed_bar, notes="",
                 records_dir=None, say=print):
        self.fixed = (gate, script_path, started_at, rig, firmware, parameters)
        self.bar, self.notes, self.say = proposed_bar, notes, say
        self.folder = os.path.join(phase_dir(records_dir), OPEN_DIR, f"{gate}-{re.sub('[^0-9]', '', started_at)}-{os.getpid()}")
        self.saved = 0
        self.told = False
        self.alive = None             # locked while this process lives: nobody takes a running run for a dead one

    def save(self, summary, raw_tables):
        gate, script_path, started_at, rig, firmware, parameters = self.fixed
        files, _twice = _files(raw_tables, None)
        doc = _document(_next_id(self.folder, gate, started_at), gate, script_path, started_at, rig, firmware, parameters,
                        files, summary, self.bar, "no_bar", self.notes)
        try:
            os.makedirs(self.folder, exist_ok=True)
            if self.alive is None:
                self.alive = _hold(os.path.join(self.folder, ALIVE))
            _write_folder(os.path.join(self.folder, str(self.saved + 1)), json.loads(json.dumps(doc)), files)
        except OSError as exc:
            if not self.told:
                self.say(f"THE DISK REFUSES THE RECORD ({exc}). The run goes on; make room before it ends.")
                self.told = True
            return
        shutil.rmtree(os.path.join(self.folder, str(self.saved)), ignore_errors=True)
        self.saved += 1

    def done(self):
        if self.alive is not None:
            self.alive.close()
        shutil.rmtree(self.folder, ignore_errors=True)


ENDED_ALONE = "The program ended without a word (its window closed, the computer off): this is its record up to the last case it finished."


def adopt_open(records_dir=None):
    """Every record a dead program left under ``_open/`` becomes a record: the folders. One that is damaged stays."""
    root = phase_dir(records_dir)
    waiting = os.path.join(root, OPEN_DIR)
    out = []
    for name in sorted(os.listdir(waiting)) if os.path.isdir(waiting) else ():
        run = os.path.join(waiting, name)
        alive = _hold(os.path.join(run, ALIVE)) if os.path.isdir(run) else None
        if alive is None:                 # its program still runs, in another window
            continue
        alive.close()
        for save in sorted((n for n in os.listdir(run) if n.isdigit()), key=int, reverse=True):
            try:
                with open(os.path.join(run, save, "record.json"), encoding="utf-8") as fh:
                    doc = json.load(fh)
                files = {}
                for entry in doc["raw_files"]:
                    with open(os.path.join(run, save, *entry["path"].split("/")), "rb") as fh:
                        files[os.path.basename(entry["path"])] = fh.read()
                doc.update(record_id=_next_id(root, doc["gate"], doc["started_at"]),
                           notes=(doc["notes"] + " " if doc["notes"] else "") + ENDED_ALONE)
                if record_problems(doc):
                    continue
                folder = _write_folder(os.path.join(root, doc["record_id"]), doc, files)
            except (OSError, ValueError, KeyError):
                continue
            if verify_record_folder(folder):
                shutil.rmtree(folder, ignore_errors=True)
                continue
            out.append(folder)
            shutil.rmtree(run, ignore_errors=True)
            break
    return out


@contextlib.contextmanager
def signals_held(late):
    """Ctrl+C, and the SIGTERM and SIGBREAK ``bench_arm.protect`` turns into it, held for the block: each that arrives
    is kept in ``late`` as a ``KeyboardInterrupt`` for the caller to raise once the record is written (verifier finding
    FVQ-1: the end reads six silent servos for up to 0.6 s, and compressing a 2-hour hold's tables took 2.2 s on a
    loaded PC, both with nothing on the screen, so a second Ctrl+C there lost the record; CPython issue 31388 defers
    SIGINT around cleanup the same way). Only the main thread can set a handler; elsewhere nothing is held."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {}
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None and signal.getsignal(sig) is not None:
            previous[sig] = signal.signal(sig, lambda _signum, _frame: late.append(KeyboardInterrupt()))
    HELD.append(previous)
    try:
        yield
    finally:
        HELD.pop()
        for sig, handler in previous.items():
            signal.signal(sig, handler)


HELD = []                                # what every open ``signals_held`` put aside: {signal: its handler}


@contextlib.contextmanager
def signals_through():
    """While somebody is asked, Ctrl+C is his way out, also inside ``signals_held``: every question of the bench goes through this
    (``keyboard.Keyboard``). No program asks there but for room on a full disk; what else needs an answer is asked before."""
    if not HELD or threading.current_thread() is not threading.main_thread():
        yield
        return
    holding = {sig: signal.signal(sig, handler) for sig, handler in HELD[-1].items()}
    try:
        yield
    finally:
        for sig, handler in holding.items():
            signal.signal(sig, handler)


def read_record(folder):
    """The document of a record's folder, or None when there is none that can be read."""
    try:
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def verify_record_folder(folder):
    """Every problem of a written record folder: its document, and every raw file present with its listed hash
    and size, nothing unlisted beside them."""
    try:
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return [f"record.json: {exc}"]
    problems = record_problems(doc)
    if problems:
        return problems
    if os.path.basename(os.path.normpath(folder)) != doc["record_id"]:
        problems.append("the folder is not named after its record_id")
    listed = set()
    for entry in doc["raw_files"]:
        path = os.path.join(folder, *entry["path"].split("/"))
        listed.add(os.path.basename(path))
        if not os.path.isfile(path):
            problems.append(f"{entry['path']} is missing")
            continue
        with open(path, "rb") as fh:
            data = fh.read()
        if sha256_bytes(data) != entry["sha256"] or len(data) != entry["bytes"]:
            problems.append(f"{entry['path']} does not match its hash or size")
    raw = os.path.join(folder, "raw")
    extra = sorted(set(os.listdir(raw)) - listed) if os.path.isdir(raw) else []
    problems += [f"raw/{name} is not listed" for name in extra]
    return problems


def read_record(folder):
    """The document of a written record folder, verified first (``verify_record_folder``); a ValueError names every
    problem."""
    problems = verify_record_folder(folder)
    if problems:
        raise ValueError(f"{folder}: " + "; ".join(problems))
    with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
        return json.load(fh)


def validate_signoff(doc):
    """The problems of an owner sign-off document (appendix proofs §1.3)."""
    return validate(doc, load_schema(SIGNOFF_SCHEMA))


# ── the rig fields every bench script asks the operator for ───────────────────
def add_rig_arguments(parser: argparse.ArgumentParser):
    """The rig fields of the record (appendix proofs §1.1); the operator states them."""
    parser.add_argument("--arm-serial", default="unknown", help="the arm's vendor sticker serial, e.g. V1-0001")
    parser.add_argument("--supply", default="unknown", help="V, A, connector, fuse")
    parser.add_argument("--pc-model", default="unknown")
    parser.add_argument("--os-build", default="unknown")
    parser.add_argument("--cpu", default="unknown")
    parser.add_argument("--ram-gb", type=float, default=0)
    parser.add_argument("--power", choices=("battery", "mains", "unknown"), default="unknown")
    parser.add_argument("--notes", default="")
    parser.add_argument("--records-dir", default=None, help="default: native/bench/records/phase1")


def rig(args, *, board="adapter", arm_role="follower", camera_mounted="none"):
    return {"arm_serial": args.arm_serial, "arm_role": arm_role, "board": board, "supply": args.supply,
            "pc": {"model": args.pc_model, "os_build": args.os_build, "cpu": args.cpu, "ram_gb": args.ram_gb,
                   "power": args.power},
            "camera_mounted": camera_mounted}
