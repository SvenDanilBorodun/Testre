# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What every Windows spike shares (spec B, B04; appendix proofs §3.1–§3.3).

* The RECORD: ``Spike`` collects checks and metrics and writes ``<out>/<spike>.json`` in the shape of
  ``schema/spike-record-1.json``, validated by ``validate_record`` before it is written. A check's
  ``ok`` is ``True``/``False`` or ``None`` for a fact that is only recorded; ``failed_checks`` and
  ``verdict`` are derived, never set by hand.
* The STANDARD-USER GATE: every spike's first check is ``<spike>.standard_user``. On Windows the
  process token is read with ctypes: the user, whether the Administrators group is in the token at
  all (enabled, or deny-only as in a UAC-filtered admin token) and the mandatory integrity level. A
  run that is not a plain standard user at Medium integrity writes a FAILED record that the
  validator refuses (``user_is_admin`` true or ``integrity`` not Medium): it proves nothing about a
  school PC.
* The RUN HELPERS: a bounded child process, nearest-rank percentiles, a file rendezvous between a
  spike and its companion (the harness's second user), the stack's interpreter paths.
* The CLI: ``summarize`` (the GitHub job's verdict step; a passing spike that judged nothing says
  so), ``validate``, ``audit`` (acceptance 4: every failed check in ``native/spikes/results/`` has its
  decided fix in ``DECISIONS.md``) and ``gate-self-test`` (the job's first step: the gate must refuse
  the runner's own administrator).

Stdlib only; runs on CPython 3.12 (CI's tests) and 3.13 (the spikes' pinned interpreter).
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SPIKES_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(SPIKES_DIR))
SCHEMA_PATH = os.path.join(HERE, "schema", "spike-record-1.json")
GROUPS_PATH = os.path.join(HERE, "groups.json")
RESULTS_DIR = os.path.join(SPIKES_DIR, "results")
DECISIONS_PATH = os.path.join(SPIKES_DIR, "DECISIONS.md")
RUNTIME_PIN_PATH = os.path.join(HERE, "stack", "runtime.json")

SCHEMA_ID = "edubotics-spike-record/1"
CONTEXT_KINDS = ("github", "schoolpc")
GITHUB_USER = "ebspike1"
COMPANION_USER = "ebspike2"
# A school PC's account name may name a person; a school-PC record never carries it.
SCHOOLPC_USER = "school-standard-user"
MAX_RECORD_BYTES = 1 << 20
SPIKE_ID = re.compile(r"^S(?:[0-9]{1,2}[a-c]?|-J|-CAM-[0-9])$")

def _reference_paths():
    """Spec B's one module naming today's reference files (``native/protocol/reference_paths.py``, which the
    school-PC kit carries too), loaded by path: a move then fails ``test_native_reference_paths.py`` instead
    of a spike on Windows."""
    spec = importlib.util.spec_from_file_location(
        "eb_spike_reference_paths", os.path.join(REPO, "native", "protocol", "reference_paths.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_REFERENCE = _reference_paths()


def reference(name):
    """Absolute path of a repository file or directory a spike reads (never writes): an entry of
    ``reference_paths.PRODUCT_PATHS``."""
    return _REFERENCE.abspath(_REFERENCE.PRODUCT_PATHS[name])


# ---------------------------------------------------------------------------------------------
# The schema: a subset interpreter of JSON Schema, enough for spike-record-1.json
# ---------------------------------------------------------------------------------------------

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "null": lambda v: v is None,
}


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def schema_errors(value, schema, root=None, where="$"):
    """Errors of ``value`` against ``schema`` (the keywords spike-record-1.json uses).

    An unknown keyword is an error too: a schema edit that relies on a keyword this subset does not
    enforce must fail loudly instead of validating nothing."""
    root = schema if root is None else root
    known = {"$schema", "$id", "$comment", "$defs", "title", "description", "$ref", "type", "const",
             "enum", "pattern", "minLength", "maxLength", "minItems", "maxItems", "items", "required",
             "properties", "additionalProperties"}
    unknown = set(schema) - known
    if unknown:
        return [f"{where}: schema keyword(s) not enforced by spike_common: {sorted(unknown)}"]
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            return [f"{where}: unsupported $ref {ref}"]
        return schema_errors(value, root["$defs"][ref[len("#/$defs/"):]], root, where)
    errors = []
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_TYPES[t](value) for t in types):
            return [f"{where}: expected {'|'.join(types)}, got {type(value).__name__}"]
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        errors.append(f"{where}: must be {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: must be one of {schema['enum']}, got {value!r}")
    if isinstance(value, str):
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errors.append(f"{where}: {value!r} does not match {schema['pattern']}")
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{where}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{where}: longer than {schema['maxLength']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{where}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{where}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(schema_errors(item, schema["items"], root, f"{where}[{i}]"))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{where}: missing {key!r}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                errors.extend(schema_errors(item, props[key], root, f"{where}.{key}"))
            elif schema.get("additionalProperties", True) is False:
                errors.append(f"{where}: unexpected key {key!r}")
    return errors


def validate_record(record, schema=None):
    """Every reason ``record`` is not a valid spike record ([] = valid)."""
    schema = load_json(SCHEMA_PATH) if schema is None else schema
    errors = schema_errors(record, schema)
    if errors or not isinstance(record, dict):
        return errors
    spike, ctx, checks = record["spike"], record["context"], record["checks"]
    if not record["record_id"].startswith(f"{spike}-{ctx['kind']}-"):
        errors.append(f"record_id {record['record_id']!r} does not name {spike} and {ctx['kind']}")
    if ctx["kind"] == "github":
        if ctx["runner_image"] is None:
            errors.append("a github record names its runner image")
        if ctx["user"] != GITHUB_USER:
            errors.append(f"a github record is written by {GITHUB_USER}, not {ctx['user']!r}")
    else:
        if ctx["runner_image"] is not None:
            errors.append("a schoolpc record has runner_image null")
        if ctx["user"] != SCHOOLPC_USER:
            errors.append(f"a schoolpc record names its user {SCHOOLPC_USER!r}, never the account")
    ids = [c["id"] for c in checks]
    if len(set(ids)) != len(ids):
        errors.append("check ids are not unique")
    for cid in ids:
        if not cid.startswith(spike + "."):
            errors.append(f"check {cid!r} does not belong to {spike}")
    first = checks[0]
    if first["id"] != f"{spike}.standard_user" or first["ok"] is not True:
        errors.append(f"the first check is {spike}.standard_user and passed")
    failed = [c["id"] for c in checks if c["ok"] is False]
    if record["failed_checks"] != failed:
        errors.append(f"failed_checks {record['failed_checks']} != the checks whose ok is false {failed}")
    if record["verdict"] != ("fail" if failed else "pass"):
        errors.append(f"verdict {record['verdict']!r} disagrees with failed_checks")
    if len(json.dumps(record).encode("utf-8")) > MAX_RECORD_BYTES:
        errors.append("record larger than 1 MiB")
    return errors


def record_id(spike, kind, date, seq):
    return f"{spike}-{kind}-{date}-{int(seq)}"


# ---------------------------------------------------------------------------------------------
# The standard-user gate
# ---------------------------------------------------------------------------------------------

class TokenFacts:
    """Who the process runs as. ``admin_member`` covers an enabled AND a deny-only Administrators
    group (a UAC-filtered admin token): either way the account can elevate."""

    __slots__ = ("user", "admin_enabled", "admin_member", "integrity", "detail")

    def __init__(self, user, admin_enabled, admin_member, integrity, detail=""):
        self.user = user
        self.admin_enabled = admin_enabled
        self.admin_member = admin_member
        self.integrity = integrity
        self.detail = detail

    @property
    def is_standard_user(self):
        return not self.admin_enabled and not self.admin_member and self.integrity == "Medium"


_INTEGRITY = {0x0000: "Untrusted", 0x1000: "Low", 0x2000: "Medium", 0x2100: "MediumPlus",
              0x3000: "High", 0x4000: "System", 0x5000: "Protected"}


def _windows_token_facts():  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                             wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi32.CreateWellKnownSid.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.POINTER(wintypes.DWORD)]
    advapi32.CheckTokenMembership.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)]
    advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    advapi32.GetUserNameW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    TOKEN_QUERY, TOKEN_GROUPS, TOKEN_INTEGRITY = 0x0008, 2, 25
    WIN_BUILTIN_ADMINISTRATORS_SID = 26
    SE_GROUP_ENABLED, SE_GROUP_USE_FOR_DENY_ONLY = 0x4, 0x10

    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    size = wintypes.DWORD(256)
    name = ctypes.create_unicode_buffer(256)
    user = name.value if advapi32.GetUserNameW(name, ctypes.byref(size)) else os.environ.get("USERNAME", "?")

    admin_sid = ctypes.create_string_buffer(68)
    sid_size = wintypes.DWORD(68)
    if not advapi32.CreateWellKnownSid(WIN_BUILTIN_ADMINISTRATORS_SID, None, admin_sid, ctypes.byref(sid_size)):
        raise OSError(ctypes.get_last_error(), "CreateWellKnownSid")
    enabled = wintypes.BOOL(0)
    if not advapi32.CheckTokenMembership(None, admin_sid, ctypes.byref(enabled)):
        raise OSError(ctypes.get_last_error(), "CheckTokenMembership")

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        raise OSError(ctypes.get_last_error(), "OpenProcessToken")
    try:
        def info(cls):
            need = wintypes.DWORD(0)
            advapi32.GetTokenInformation(token, cls, None, 0, ctypes.byref(need))
            buf = ctypes.create_string_buffer(need.value)
            if not advapi32.GetTokenInformation(token, cls, buf, need, ctypes.byref(need)):
                raise OSError(ctypes.get_last_error(), "GetTokenInformation")
            return buf

        groups_buf = info(TOKEN_GROUPS)
        count = wintypes.DWORD.from_buffer(groups_buf).value
        offset = ctypes.sizeof(ctypes.c_void_p)  # DWORD GroupCount padded to pointer alignment
        member, deny_only = False, False
        for i in range(count):
            entry = SID_AND_ATTRIBUTES.from_buffer(groups_buf, offset + i * ctypes.sizeof(SID_AND_ATTRIBUTES))
            if advapi32.EqualSid(entry.Sid, admin_sid):
                member = True
                deny_only = bool(entry.Attributes & SE_GROUP_USE_FOR_DENY_ONLY) and not (
                    entry.Attributes & SE_GROUP_ENABLED)

        label_buf = info(TOKEN_INTEGRITY)
        label = SID_AND_ATTRIBUTES.from_buffer(label_buf, 0)
        sub_count = advapi32.GetSidSubAuthorityCount(label.Sid)[0]
        rid = advapi32.GetSidSubAuthority(label.Sid, sub_count - 1)[0]
    finally:
        kernel32.CloseHandle(token)
    detail = f"Administrators in token: {'deny-only' if deny_only else ('yes' if member else 'no')}; " \
             f"integrity RID 0x{rid:04x}"
    return TokenFacts(user, bool(enabled.value), member, _INTEGRITY.get(rid, f"0x{rid:04x}"), detail)


def gate_self_test(tokens=None, out=None):
    """The negative control of the standard-user gate on real Windows (review CI-15): run as the GitHub
    runner's own elevated administrator, the token reader must SEE the Administrators group and the
    gate must refuse. 0 only then; 1 when the reader missed the group, read an enabled group at an
    integrity other than High (an elevated token is High), or the gate let the token through.

    A UAC-filtered administrator (the group deny-only, Medium) also passes: the reader saw the group
    and the gate refused, which is what the control proves."""
    out = sys.stdout if out is None else out
    t = tokens if tokens is not None else token_facts()
    consistent = t.integrity == "High" if t.admin_enabled else True
    ok = bool(t.admin_member) and not t.is_standard_user and consistent
    print(json.dumps({"user": t.user, "admin_enabled": t.admin_enabled, "admin_member": t.admin_member,
                      "integrity": t.integrity, "detail": t.detail, "gate_refuses": not t.is_standard_user}),
          file=out)
    print("gate self-test: " + ("the gate refuses this administrator (as it must)" if ok else
                                "FAILED: the token reader or the gate let an administrator through"), file=out)
    return 0 if ok else 1


def _posix_token_facts():
    import getpass
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    return TokenFacts(getpass.getuser(), is_root, is_root, "n/a (not Windows)", "posix development run")


def token_facts():
    return _windows_token_facts() if sys.platform == "win32" else _posix_token_facts()


# ---------------------------------------------------------------------------------------------
# Host facts
# ---------------------------------------------------------------------------------------------

def _windows_os_facts():  # pragma: no cover - Windows only
    import winreg
    ver = sys.getwindowsversion()
    build, ubr, edition = f"10.0.{ver.build}", None, "?"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            try:
                ubr = winreg.QueryValueEx(key, "UBR")[0]
            except OSError:
                pass
            for value in ("EditionID", "ProductName"):
                try:
                    edition = str(winreg.QueryValueEx(key, value)[0])
                    break
                except OSError:
                    continue
    except OSError:
        pass
    return (f"{build}.{ubr}" if ubr is not None else build), edition


def host_facts(facts_path=None, commit=None):
    """The record's context facts that are not about the token. The harness (running as the
    runner's administrator) writes the ones a standard user cannot read (the runner image, Defender's
    real-time state) into ``context.json``; the rest is read here."""
    facts = {}
    if facts_path and os.path.isfile(facts_path):
        try:
            facts = load_json(facts_path)
        except (OSError, ValueError):
            facts = {}
    if sys.platform == "win32":  # pragma: no cover - Windows only
        os_build, edition = _windows_os_facts()
    else:
        os_build, edition = f"posix {platform.release()}", platform.system()
    return {
        "runner_image": facts.get("runner_image"),
        "os_build": facts.get("os_build") or os_build,
        "edition": facts.get("edition") or edition,
        "python": platform.python_version(),
        "commit": commit or facts.get("commit") or "",
        "defender_realtime": facts.get("defender_realtime"),
    }


# ---------------------------------------------------------------------------------------------
# The record builder
# ---------------------------------------------------------------------------------------------

class Spike:
    """One spike run's record. Checks keep their order; the first is the standard-user gate."""

    def __init__(self, spike, kind, out_dir, *, commit="", seq=1, facts_path=None, date=None,
                 tokens=None, facts=None):
        if not SPIKE_ID.match(spike):
            raise ValueError(f"not a spike id: {spike}")
        self.spike = spike
        self.kind = kind
        self.out_dir = out_dir
        self.date = date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
        self.seq = seq
        self.tokens = tokens if tokens is not None else token_facts()
        self.facts = facts if facts is not None else host_facts(facts_path, commit)
        self.public_user = SCHOOLPC_USER if kind == "schoolpc" else self.tokens.user
        self.redact = Redactor.for_this_machine(self.tokens.user) if kind == "schoolpc" else None
        self.checks = []
        self.metrics = {}

    # -- checks ------------------------------------------------------------------------------
    def check(self, name, expected, observed, ok, detail=""):
        if ok not in (True, False, None):
            raise TypeError("ok is True, False or None")
        self.checks.append({"id": f"{self.spike}.{name}", "expected": _clip(expected, 400),
                            "observed": _clip(observed, 400), "ok": ok, "detail": _clip(detail, 4000)})
        return ok

    def info(self, name, observed, detail="", expected="recorded"):
        return self.check(name, expected, observed, None, detail)

    def metric(self, key, value):
        self.metrics[key] = value

    def failed(self):
        return [c["id"] for c in self.checks if c["ok"] is False]

    def gate(self):
        """The first check. False: not a standard user — the caller writes the record and stops."""
        t = self.tokens
        observed = "standard_user" if t.is_standard_user else (
            "administrator" if (t.admin_enabled or t.admin_member) else f"integrity {t.integrity}")
        if not t.is_standard_user:
            observed = "not_standard_user: " + observed
        self.check("standard_user", "standard_user (no Administrators group in the token, Medium integrity)",
                   observed, t.is_standard_user, f"user {self.public_user}; {t.detail}")
        return t.is_standard_user

    # -- the record ---------------------------------------------------------------------------
    def record(self):
        failed = self.failed()
        rec = {
            "schema": SCHEMA_ID,
            "spike": self.spike,
            "record_id": record_id(self.spike, self.kind, self.date, self.seq),
            "context": {
                "kind": self.kind,
                "runner_image": self.facts.get("runner_image"),
                "os_build": self.facts.get("os_build"),
                "edition": self.facts.get("edition"),
                "user": self.public_user,
                "user_is_admin": bool(self.tokens.admin_enabled or self.tokens.admin_member),
                "integrity": self.tokens.integrity,
                "python": self.facts.get("python"),
                "commit": self.facts.get("commit"),
                "defender_realtime": self.facts.get("defender_realtime"),
            },
            "checks": list(self.checks),
            "metrics": self.metrics,
            "verdict": "fail" if failed else "pass",
            "failed_checks": failed,
        }
        if self.redact is not None:
            rec["checks"] = [dict(c, observed=_clip(self.redact.text(c["observed"]), 400),
                                  detail=_clip(self.redact.text(c["detail"]), 4000)) for c in self.checks]
            rec["metrics"] = self.redact(self.metrics)
        return rec

    def write(self, name=None):
        """Write ``<out>/<spike>.json`` atomically (always: an invalid record is evidence too) and
        return the validation errors ([] = a valid record)."""
        rec = self.record()
        errors = validate_record(rec)
        os.makedirs(self.out_dir, exist_ok=True)
        write_json_atomic(os.path.join(self.out_dir, name or f"{self.spike}.json"), rec)
        return errors


class Redactor:
    """Replaces what would name a person, a machine or a school in the free text of a school-PC record
    (each check's ``observed`` and ``detail``, the metrics' values) and log; the record's structure
    (ids, verdict, keys) is never touched. In this order, case-insensitively:

    * ``paths``: the profile folder, as a path (long, forward-slash and 8.3 spellings);
    * ``hosts``: the computer's name as a whole word TOGETHER WITH any DNS suffix after it
      (``R101-PC07``, ``R101-PC07.schule.local``, ``\\\\R101-PC07\\C$``), a sentence's full stop
      left in place;
    * ``domains``: the school's DNS domain and every name under it (``dc01.schule.local``);
    * ``words``: the account name and the NetBIOS domain as whole words (``SCHULE\\anna.muster``).

    A whole word: not preceded by a name character or a dot, not followed by a name character or by a
    dot that starts another label (so ``R101-PC070`` and ``anna.muster.old`` are other names)."""

    _BEFORE = r"(?<![A-Za-z0-9_.-])"
    _AFTER = r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"

    def __init__(self, paths=(), words=(), hosts=(), domains=()):
        self.rules = [(re.compile(re.escape(p), re.IGNORECASE), new) for p, new in
                      sorted(((p, n) for p, n in paths if p and len(p) >= 3), key=lambda pn: -len(pn[0]))]
        self.rules += [(re.compile(self._BEFORE + re.escape(h) + r"(?:\.[A-Za-z0-9-]+)*" + self._AFTER,
                                   re.IGNORECASE), new) for h, new in hosts if h and len(h) >= 2]
        self.rules += [(re.compile(self._BEFORE + r"(?:[A-Za-z0-9-]+\.)*" + re.escape(d.strip(".")) + self._AFTER,
                                   re.IGNORECASE), new) for d, new in domains if d and len(d.strip(".")) >= 2]
        self.rules += [(re.compile(self._BEFORE + re.escape(w) + self._AFTER, re.IGNORECASE), new)
                       for w, new in words if w and len(w) >= 2]

    @classmethod
    def for_this_machine(cls, user):
        home = os.path.expanduser("~")
        homes = [home, home.replace("\\", "/"), _short_path(home)]
        return cls(paths=[(h, "%USERPROFILE%") for h in homes if h],
                   hosts=[(os.environ.get("COMPUTERNAME", ""), "<computer>")],
                   domains=[(os.environ.get("USERDNSDOMAIN", ""), "<domain>")],
                   words=[(user, SCHOOLPC_USER), (os.environ.get("USERDOMAIN", ""), "<domain>")])

    def text(self, value):
        for pattern, new in self.rules:
            value = pattern.sub(lambda _m, n=new: n, value)
        return value

    def __call__(self, obj):
        if isinstance(obj, str):
            return self.text(obj)
        if isinstance(obj, list):
            return [self(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self(v) for k, v in obj.items()}
        return obj


def _short_path(path):
    """The 8.3 spelling of ``path`` on Windows (``C:\\Users\\ANNAMU~1``), else None."""
    if sys.platform != "win32":
        return None
    import ctypes  # pragma: no cover - Windows only
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
    return buf.value if n and buf.value != path else None


def _clip(value, limit):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def write_json_atomic(path, obj):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------------------------
# The common command line of every spike script
# ---------------------------------------------------------------------------------------------

def parser(spike, description):
    p = argparse.ArgumentParser(prog=f"{spike.lower()}", description=description)
    p.add_argument("--context", choices=CONTEXT_KINDS + ("dev",), required=True,
                   help="github (the harness on a spike branch), schoolpc (the kit), dev (a local try; "
                        "its record is never a result)")
    p.add_argument("--out", required=True, help="the records directory")
    p.add_argument("--work", required=True, help="a work directory this user may write")
    p.add_argument("--facts", default=None, help="the harness's context.json")
    p.add_argument("--commit", default="", help="the 40-hex commit the spike ran from")
    p.add_argument("--seq", type=int, default=1, help="the run number in the record id")
    p.add_argument("--rendezvous", default=None,
                   help="a directory shared with the companion (the harness's second user)")
    return p


def run_spike(spike_id, description, body, argv=None, extra_args=None):
    """Parse the common arguments, gate, run ``body(spike, args)``, write the record.

    ``body`` adds its checks; an exception it raises becomes the failed check
    ``<spike>.spike_completed`` (the record is still written). A companion role
    (``args.role`` other than ``main``) is dispatched by the script itself, never through here.
    Exit code: 0 when a valid record was written (its verdict is judged by ``summarize``),
    3 when the record is invalid (not a standard user), 2 when nothing could be written."""
    p = parser(spike_id, description)
    if extra_args:
        extra_args(p)
    args = p.parse_args(argv)
    kind = args.context
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    spike = Spike(spike_id, kind, args.out, commit=args.commit, seq=args.seq, facts_path=args.facts)
    log = Log(os.path.join(args.out, f"{spike_id}.log"), spike.redact)
    spike.dev = args.context == "dev"
    log.line(f"{spike_id} start: context={args.context} user={spike.public_user} python={platform.python_version()}")
    if spike.gate() or spike.dev:  # a dev run is never a result; it runs the body to try it
        started = time.monotonic()
        try:
            body(spike, args, log)
            spike.check("spike_completed", "the spike ran to its end", "completed", True)
        except Exception as exc:  # noqa: BLE001 - a crash is a result, recorded
            log.line(traceback.format_exc())
            spike.check("spike_completed", "the spike ran to its end",
                        f"crashed: {type(exc).__name__}", False, _last_line(traceback.format_exc()))
        spike.metric("spike_seconds", round(time.monotonic() - started, 3))
    else:
        log.line("not a standard user: the record is written as evidence and is invalid")
    try:
        errors = spike.write()
    except OSError as exc:
        log.line(f"record not written: {exc}")
        return 2
    for err in errors:
        log.line(f"record invalid: {err}")
    log.line(f"{spike_id} end: verdict={spike.record()['verdict']} failed={spike.failed()}")
    if spike.dev:
        return 0
    return 3 if errors else 0


def _last_line(text):
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


class Log:
    """The spike's own log file (a scheduled task captures no output). English, no secrets; on a
    school PC redacted like the record."""

    def __init__(self, path, redact=None):
        self.path = path
        self.redact = redact

    def line(self, text):
        if self.redact is not None:
            text = self.redact(str(text))
        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            for ln in str(text).splitlines() or [""]:
                fh.write(f"{stamp} {ln}\n")


# ---------------------------------------------------------------------------------------------
# Run helpers
# ---------------------------------------------------------------------------------------------

class Result:
    __slots__ = ("rc", "out", "err", "seconds", "timed_out")

    def __init__(self, rc, out, err, seconds, timed_out):
        self.rc, self.out, self.err, self.seconds, self.timed_out = rc, out, err, seconds, timed_out

    @property
    def ok(self):
        return self.rc == 0 and not self.timed_out

    def tail(self, n=12):
        text = (self.err or "") + (self.out or "")
        return "\n".join(text.strip().splitlines()[-n:])


def run(cmd, timeout, env=None, cwd=None):
    """Run ``cmd`` (a list), bounded by ``timeout`` seconds; never raises for the child's sake."""
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, cwd=cwd)
        return Result(proc.returncode, proc.stdout, proc.stderr, time.monotonic() - started, False)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return Result(None, out, err, time.monotonic() - started, True)
    except OSError as exc:
        return Result(None, "", f"{type(exc).__name__}: {exc}", time.monotonic() - started, False)


def last_json_line(text):
    """The last stdout line that parses as a JSON object (probes print exactly one)."""
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                return obj
    return None


def percentile(values, p):
    """Nearest-rank percentile (p in [0, 100]) of a non-empty sequence."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile of nothing")
    rank = max(1, -(-len(ordered) * p // 100))
    return ordered[min(len(ordered), int(rank)) - 1]


class Rendezvous:
    """A directory shared by a spike and its companion: ``post`` writes ``<name>.json``
    atomically, ``wait`` polls for it. Never carries a secret (ports, pids, phases only)."""

    def __init__(self, folder, poll_s=0.05):
        self.folder = folder
        self.poll_s = poll_s
        os.makedirs(folder, exist_ok=True)

    def post(self, name, obj):
        write_json_atomic(os.path.join(self.folder, f"{name}.json"), obj)

    def read(self, name):
        try:
            return load_json(os.path.join(self.folder, f"{name}.json"))
        except (OSError, ValueError):
            return None

    def wait(self, name, timeout_s):
        deadline = time.monotonic() + timeout_s
        while True:
            obj = self.read(name)
            if obj is not None or time.monotonic() >= deadline:
                return obj
            time.sleep(self.poll_s)


# ---------------------------------------------------------------------------------------------
# The stack S7 builds and S8, S9, S10 and S16 use
# ---------------------------------------------------------------------------------------------

def venv_python(venv):
    return os.path.join(venv, "Scripts", "python.exe") if sys.platform == "win32" else os.path.join(venv, "bin", "python")


def stack_dirs(work):
    base = os.path.join(work, "stack")
    return {"base": base, "venv": os.path.join(base, "venv"), "capture": os.path.join(base, "capture-venv"),
            "stripped": os.path.join(base, "venv-stripped")}


def stack_python(work, which="venv"):
    """The interpreter of a stack venv, or None when S7 (or S16 for ``capture``) did not build it."""
    path = venv_python(stack_dirs(work)[which])
    return path if os.path.isfile(path) else None


def child_env(extra=None):
    """An environment for a probe: the user's, minus anything that could redirect an import."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PIP_", "VIRTUAL_ENV"))}
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def probe(name):
    """Absolute path of a probe script (run inside a stack interpreter)."""
    return os.path.join(HERE, "probes", name)


# ---------------------------------------------------------------------------------------------
# Groups, summary, audit
# ---------------------------------------------------------------------------------------------

def load_groups():
    return load_json(GROUPS_PATH)["groups"]


def group_spikes(group, kind):
    """The spikes of ``group`` that run in ``kind`` (``github`` / ``schoolpc``), in order."""
    groups = load_groups()
    if group not in groups:
        raise KeyError(f"no spike group {group!r} (known: {sorted(groups)})")
    return [s for s in groups[group] if kind in s["runs_in"]]


def judged_checks(record):
    """The checks that judged something: not the gate, not ``spike_completed``, ``ok`` not None. A
    passing record without one (S13a on GitHub: no USB) proved nothing, and ``summarize`` says so."""
    spike = record["spike"]
    skip = {f"{spike}.standard_user", f"{spike}.spike_completed"}
    return [c for c in record["checks"] if c["id"] not in skip and c["ok"] is not None]


def summarize(records_dir, group, kind, out=sys.stdout):
    """One line per expected spike; 0 when every one left a valid passing record."""
    spikes = group_spikes(group, kind)
    if not spikes:
        print(f"group {group}: no spike runs in {kind} on this branch", file=out)
        return 4
    worst = 0
    for s in spikes:
        path = os.path.join(records_dir, f"{s['spike']}.json")
        if not os.path.isfile(path):
            print(f"{s['spike']}: NO RECORD", file=out)
            worst = 1
            continue
        try:
            rec = load_json(path)
        except ValueError as exc:
            print(f"{s['spike']}: UNREADABLE ({exc})", file=out)
            worst = 1
            continue
        errors = validate_record(rec)
        if errors:
            print(f"{s['spike']}: INVALID ({errors[0]})", file=out)
            worst = 1
            continue
        status = "PASS" if rec["verdict"] == "pass" else "FAIL " + ", ".join(rec["failed_checks"])
        if rec["verdict"] == "pass" and not judged_checks(rec):
            facts = sum(1 for c in rec["checks"] if c["ok"] is None)
            status = f"PASS (nothing judged: {facts} recorded facts only)"
        print(f"{s['spike']}: {status} ({rec['record_id']})", file=out)
        if rec["verdict"] != "pass":
            worst = 1
    return worst


_DECISION_ROW = re.compile(r"^\|\s*`(?P<check>S[^`.]*\.[a-z0-9_]+)`\s*\|(?P<rest>.*)\|\s*$")


def decisions(path=DECISIONS_PATH):
    """check id -> the decided-fix cell of its row in ``DECISIONS.md``'s "Observed failures" table."""
    rows, in_table = {}, False
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("## "):
                in_table = line.strip().lower().startswith("## observed failures")
                continue
            m = _DECISION_ROW.match(line.rstrip("\n")) if in_table else None
            if m:
                cells = [c.strip() for c in m.group("rest").split("|")]
                rows[m.group("check")] = cells[-2] if len(cells) >= 2 else ""
    return rows


def audit(results_dir=RESULTS_DIR, decisions_path=DECISIONS_PATH, require_complete=False):
    """Acceptance 4's rules over the committed results: every record valid, every failed check with
    a decided fix (never empty, never "TBD"), and with ``require_complete`` every spike of every group
    with a record in each context its ``records_required_in`` names. Returns the errors."""
    errors, found = [], {}
    rows = decisions(decisions_path) if os.path.isfile(decisions_path) else {}
    for kind in CONTEXT_KINDS:
        folder = os.path.join(results_dir, kind)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(folder, name)
            try:
                rec = load_json(path)
            except ValueError as exc:
                errors.append(f"{kind}/{name}: unreadable ({exc})")
                continue
            for err in validate_record(rec):
                errors.append(f"{kind}/{name}: {err}")
            if not isinstance(rec, dict) or "spike" not in rec:
                continue
            # A later run's record keeps the first one's file: its own name ends in its run's date.
            names = {f"{rec['spike']}.json", f"{rec['spike']}-{str(rec.get('record_id')).split('-')[-2:][0]}.json"}
            if name not in names or (rec.get("context") or {}).get("kind") != kind:
                errors.append(f"{kind}/{name}: a {kind} record is results/{kind}/<spike>.json or <spike>-<its run's "
                              f"date>.json")
            found.setdefault(rec["spike"], set()).add(kind)
            for cid in rec.get("failed_checks") or []:
                fix = rows.get(cid, "")
                if not fix or fix.upper().startswith(("TBD", "PENDING", "?")):
                    errors.append(f"{kind}/{name}: failed check {cid} has no decided fix in DECISIONS.md")
    if require_complete:
        for group, spikes in load_groups().items():
            for s in spikes:
                for kind in s["records_required_in"]:
                    if kind not in found.get(s["spike"], set()):
                        errors.append(f"{s['spike']} ({group}): no {kind} record in results/{kind}/")
    return errors


def main(argv=None):
    p = argparse.ArgumentParser(description="Spike records: summarize a run, validate files, audit results.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("summarize", help="the GitHub job's verdict: one line per spike of the group")
    s.add_argument("--records", required=True)
    s.add_argument("--group", required=True)
    s.add_argument("--context", choices=CONTEXT_KINDS, required=True)
    v = sub.add_parser("validate", help="validate record files")
    v.add_argument("paths", nargs="+")
    sub.add_parser("gate-self-test", help="Windows: the gate must refuse this (administrator) process")
    a = sub.add_parser("audit", help="acceptance 4: records valid, every failed check decided")
    a.add_argument("--results", default=RESULTS_DIR)
    a.add_argument("--decisions", default=DECISIONS_PATH)
    a.add_argument("--complete", action="store_true", help="also require every record the groups name")
    args = p.parse_args(argv)
    if args.cmd == "summarize":
        return summarize(args.records, args.group, args.context)
    if args.cmd == "gate-self-test":
        if sys.platform != "win32":
            print("gate-self-test reads a Windows token; this is not Windows")
            return 2
        return gate_self_test()
    if args.cmd == "validate":
        bad = 0
        for path in args.paths:
            try:
                errors = validate_record(load_json(path))
            except ValueError as exc:
                errors = [f"unreadable: {exc}"]
            print(f"{path}: {'valid' if not errors else 'INVALID: ' + '; '.join(errors)}")
            bad |= bool(errors)
        return 1 if bad else 0
    errors = audit(args.results, args.decisions, args.complete)
    for err in errors:
        print(err)
    print("audit: ok" if not errors else f"audit: {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
