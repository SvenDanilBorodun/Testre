# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""`main`'s cloud keeps serving the 2.41.x clients (spec C, C4-00, item 9).

From C4-00 on every merge to `main` deploys the cloud API (W2) while the
Windows GUIs, the robots and the Pis stay on `release/2.41`. The fixtures in
`fixtures/legacy_client_241/` were recorded from EVERY `v2.41.*` tag by
`tools/record_legacy_client_contract.py` (owner decision D7, review CI-3: a PC
not yet updated still runs an older 2.41.x): what the CLIENTS of all those tags
send and read, together (the student SPA build, the GUI, the Pi agent, the
robot's cloud-inference client), and what the newest tag's servers answered
(every 2.41.x client talks to the API deployed today, never to its own tag's).
Each fixture file is pinned by its sha256. This test holds `main`'s servers to
it with the tool's own extraction:

* every recorded route is still declared and still listed where the tag listed
  it (the any-origin list a Pi's SPA needs, `/version` public);
* no recorded answer key is gone or changed its JSON type, and a key a client
  reads that the tag answered on every branch is still on every branch;
* every body key the tag's API read is still read, the keys the clients send
  among them, and no new body key or query parameter is required;
* no query bound is narrowed, no query default changed, and every query value
  a client sends is still accepted;
* every status a client branches on that the tag's route could answer is still
  answered; no recorded rate limit is tightened or moved from per-user to
  per-address; the CORS headers and methods are still allowed; every API
  `code` a client branches on is still answered;
* the trajectory robot-profile tags keep their widths;
* the cloud protocol's paths, headers, base URL, caps and patterns are the
  tag's, the Modal server still routes every path the robot posts to and
  answers its statuses, the recorded frames still decode to the recorded
  fields, and the server still writes every answer key the robot reads;
* every anon RPC the tag's Modal container calls still exists in `main`'s
  migrations with every argument, granted to anon; `LIVE_COLUMNS` and the
  Realtime filter columns are still granted.

`DELIBERATE_CHANGES` is the reviewed exception list: a problem named there
(with the owner decision behind it) no longer fails, and an entry that no
longer matches a problem fails as stale. Each mutation test patches a copy of
one source file and proves the check turns red; `TheReviewersMutationsTurnItRed`
holds the six edits verification round R1 (CI-2) found missed. `/version` is
also checked on the executed handler (`cloud_training_api/app/tests/
test_legacy_version_keys.py`). Re-recording is a deliberate act: `--check`
against every tag must stay clean, and a new `v2.41.*` tag is recorded by hand
before its W6 (a checkout with the tags turns this test red until it is; CI
checks out none).
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = Path(__file__).resolve().parent / "tools" / "record_legacy_client_contract.py"
_spec = importlib.util.spec_from_file_location("record_legacy_client_contract", TOOL)
rec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rec)

CHUNK_ENGINE = rec.INFERENCE_PKG + "/chunk_engine.py"
IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"

# Reviewed exceptions: {problem text exactly as reported: why it is allowed}.
# Add an entry only with the owner's decision named in its reason; an entry
# that matches no problem any more fails as stale. Empty: main serves every
# 2.41.x client unchanged.
# One change this test cannot see, since no key, type or status moves (conductor, 2026-12-27; C5-07): the reserve
# answers a 2.41.x page 409 for a model of the V1. That page and its robot cannot tell it from an OMX's, and its first
# row would throw an OMX into a V1's pose. No 2.41.x robot ever recorded such a model, so no school loses one
# (app/tests/test_inference_dataset_robot.py::WhoGetsAV1sModel).
DELIBERATE_CHANGES: dict[str, str] = {}

# The recorded fixtures, byte for byte (owner decision D7). A re-recording
# changes them only deliberately: update these together with the files.
FIXTURE_SHA256 = {
    "cloud_api.json": "f24c2bd5d9dbf6ad4e09d88bd528f9bb780a381e4caaaf4afa3adb0019c9747b",  # gitleaks:allow (a checksum)
    "cloud_inference.json": "1972defe4656a8f66dcb1dbb183e2cff9aa38e26514e9b9820bd9352003ffc9b",
    "supabase_reads.json": "7d7fb7e6c81ea4ec5c29b79e48f2cfcb936755606b3b4bf22ad0e669ab335b97",
}

# Constants of cloud_protocol whose rule is not „equal to the tag's".
SUPERSET_CONSTANTS = ("SERVER_ACCEPTS", "BYE_REASONS")  # what the server accepts from the robot may grow
FREE_CONSTANTS = ("PROTOCOL_VERSION",)  # the 2.41.x robot never reads the server's version
LOWER_BOUNDS, UPPER_BOUNDS = ("ge", "gt", "min_length"), ("le", "lt", "max_length")


def fixture(name: str) -> dict:
    return json.loads((rec.FIXTURES / name).read_text(encoding="utf-8"))


def _require_numpy(test: unittest.TestCase) -> None:
    """The robot's cloud_protocol imports numpy. CI installs it: a lost numpy
    fails there, and only skips on a bare local interpreter."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        if IN_CI:
            raise
        test.skipTest("numpy is not installed")


# ── Comparisons ─────────────────────────────────────────────────────────────

def answer_problems(recorded: dict, current: dict, where: str, reads: set) -> list[str]:
    """A recorded answer shape against main's: every key still there, every
    known type unchanged (an unknown recorded type checks presence only), and a
    key a client reads that every branch of the tag answered still on every
    branch of main's."""
    if recorded["types"] == ["any"]:
        return []
    if current["types"] != recorded["types"]:
        return [f"{where}: was {recorded['types']}, is {current['types']}"]
    out = []
    if "keys" in recorded:
        keys = current.get("keys")
        if keys is None:
            return [f"{where}: its keys can no longer be read"]
        was_optional, is_optional = set(recorded.get("optional", [])), set(current.get("optional", []))
        for key, shape in recorded["keys"].items():
            if key not in keys:
                out.append(f"{where}.{key}: gone")
                continue
            if key in reads and key not in was_optional and key in is_optional:
                out.append(f"{where}.{key}: no longer in every answer (the 2.41.x clients read it)")
            out += answer_problems(shape, keys[key], f"{where}.{key}", reads)
    if "items" in recorded:
        if "items" not in current:
            return out + [f"{where}[]: its items can no longer be read"]
        out += answer_problems(recorded["items"], current["items"], f"{where}[]", reads)
    return out


def accepts_problems(recorded: dict, current: dict, where: str) -> list[str]:
    """A recorded body field against main's: main still accepts every type the
    tag accepted (widening is fine, narrowing is not)."""
    if "any" in recorded["types"] or "any" in current["types"]:
        return []
    missing = sorted(set(recorded["types"]) - set(current["types"]))
    return [f"{where}: no longer accepts {missing}"] if missing else []


def request_problems(route: dict, current: dict | None, where: str) -> list[str]:
    recorded = route["request"]
    sent = route.get("client_body") or []
    if recorded is None:
        if current and current["source"] == "model" and any(f["required"] for f in current["fields"].values()):
            return [f"{where}: requires a body a 2.41.x client does not send"]
        return []
    if current is None:
        return [f"{where}: no longer reads its body"]
    rec_keys = recorded.get("fields") or {k: None for k in recorded.get("keys", [])}
    cur_keys = current.get("fields") or {k: None for k in current.get("keys", [])}
    out = []
    for key in sorted(set(rec_keys) | set(sent)):
        if key not in cur_keys:
            out.append(f"{where}: no longer reads body key {key!r}")
        elif rec_keys.get(key) is not None and cur_keys[key] is not None:
            out += accepts_problems(rec_keys[key]["shape"], cur_keys[key]["shape"], f"{where} body.{key}")
    if current["source"] == "model":
        for key, field in current["fields"].items():
            was = recorded.get("fields", {}).get(key)
            if field["required"] and not (was and was["required"]):
                out.append(f"{where}: now requires body key {key!r}")
    return out


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def query_problems(route: dict, current: dict, where: str) -> list[str]:
    """No new required query parameter, no narrowed bound or changed default,
    and every value a 2.41.x client sends still accepted."""
    recorded, sent = route["query"], route["client_query"]
    out = []
    for name, info in current.items():
        if info["required"] and not recorded.get(name, {}).get("required"):
            out.append(f"{where}: requires the new query parameter {name!r}")
    for name, info in recorded.items():
        now = current.get(name)
        if now is None:
            if name in sent:
                out.append(f"{where}: no longer reads the query {name!r} a 2.41.x client sends")
            continue
        if "default" in info and now.get("default") != info["default"]:
            out.append(f"{where}: query {name!r} default {info['default']!r} is now {now.get('default')!r}")
        for bound in LOWER_BOUNDS + UPPER_BOUNDS + ("pattern", "regex"):
            was, is_ = info.get(bound), now.get(bound)
            if is_ is None or was == is_:
                continue
            narrowed = was is None or not (_number(was) and _number(is_)) or \
                (is_ > was if bound in LOWER_BOUNDS else is_ < was)
            if narrowed:
                out.append(f"{where}: query {name!r} {bound} {was} is narrowed to {is_}")
    for name, value in sent.items():
        now = current.get(name)
        if now is None or value is None:
            continue
        checks = (("ge", lambda b: value >= b), ("gt", lambda b: value > b),
                  ("le", lambda b: value <= b), ("lt", lambda b: value < b)) if _number(value) else \
            (("min_length", lambda b: len(value) >= b), ("max_length", lambda b: len(value) <= b))
        if any(_number(now.get(b)) and not ok(now[b]) for b, ok in checks):
            out.append(f"{where}: refuses the query {name}={value!r} a 2.41.x client sends")
    return out


def rate_problems(recorded: dict, current: dict, where: str) -> list[str]:
    was, is_ = recorded["rule"], current["rule"]
    out = []
    if is_ is not None:
        if was is None:
            out.append(f"{where}: a 2.41.x client now meets a rate limit of {is_['limit']}/{is_['window']}s")
        elif is_["limit"] < was["limit"] or is_["window"] > was["window"]:
            out.append(f"{where}: rate limit {was['limit']}/{was['window']}s is tightened to "
                       f"{is_['limit']}/{is_['window']}s")
    if recorded["per_user"] and not current["per_user"]:
        out.append(f"{where}: its rate limit is keyed per client address instead of per user "
                   "(a classroom shares one NAT address)")
    return out


# ── The checks, on any tree (main's working tree, or a patched copy) ────────

def api_problems(tree) -> list[str]:
    doc = fixture("cloud_api.json")
    index = rec.Index(tree)
    declared = rec.declared_routes(index)
    any_origin = set(rec.any_origin_routes(tree))
    public = set(rec.public_read_paths(tree))
    out = []
    for route in doc["routes"]:
        key = (route["method"], route["path"])
        where = f"{route['method']} {route['path']}"
        if key not in declared:
            out.append(f"{where}: no longer declared")
            continue
        if route["listed"] == "any_origin" and key not in any_origin:
            out.append(f"{where}: no longer on _ANY_ORIGIN_BEARER_ROUTES (a Pi's SPA fails its preflight)")
        if route["listed"] == "public_read" and route["path"] not in public:
            out.append(f"{where}: no longer on _PUBLIC_READ_PATHS")
        mod, fn, deco = declared[key]
        try:
            response = rec.response_shape(index, mod, fn, deco)
            request = rec.request_shape(index, mod, fn)
        except rec.Unresolved as exc:
            out.append(f"{where}: cannot read main's handler ({exc})")
            continue
        out += answer_problems(route["response"], response, f"{where} answer", set(route["client_reads"]))
        out += request_problems(route, request, where)
        out += query_problems(route, rec.query_params(index, mod, fn, route["path"]), where)
        answered = set(rec.route_statuses(index, mod, fn, deco))
        for status in sorted(set(route["statuses"]) & set(route["client_statuses"]) - answered):
            out.append(f"{where}: no longer answers {status}, which a 2.41.x client branches on")
        out += rate_problems(route["rate_limit"], rec.rate_limit(index, route["method"], route["path"]), where)
    codes = set(rec.api_codes(tree))
    for code in doc["client_codes"]:
        if code not in codes:
            out.append(f"code {code!r}: the API no longer answers it (the 2.41.x clients branch on it)")
    current = rec.cors(tree)
    for name, allowed in doc["cors"].items():
        missing = sorted(set(allowed) - set(current.get(name, [])))
        if missing:
            out.append(f"CORS {name}: no longer allows {missing}")
    validator = index.module(rec.TRAJECTORY_VALIDATOR)
    profiles = ast.literal_eval(validator.assigns["TRAJECTORY_ROBOT_PROFILES"])
    for tag, width in doc["trajectory_robot_profiles"].items():
        if profiles.get(tag) != width:
            out.append(f"trajectory tag {tag!r}: width {width} is now {profiles.get(tag)!r}")
    return out


def _written_keys(fn) -> set[str]:
    """Keys a builder writes into its header: dict literals and ``h['k'] = …``."""
    keys = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Dict):
            keys |= {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    keys.add(target.slice.value)
    return keys


def protocol_problems(tree) -> list[str]:
    """The protocol by AST: its constants, the Modal server's routes and
    statuses, the answer keys the robot reads, the anon RPCs."""
    doc = fixture("cloud_inference.json")
    source = tree.read(rec.CLOUD_PROTOCOL)
    constants = rec.protocol_constants(source)
    out = []
    for name, was in doc["constants"].items():
        is_ = constants.get(name)
        if name in FREE_CONSTANTS:
            continue
        if is_ is None:
            out.append(f"cloud_protocol.{name}: gone")
        elif name in SUPERSET_CONSTANTS:
            missing = sorted(set(was) - set(is_))
            if missing:
                out.append(f"cloud_protocol.{name}: no longer accepts {missing}")
        elif name == "ERROR_CODES":
            for code in sorted(set(is_) - set(was)):
                out.append(f"cloud_protocol.ERROR_CODES: the 2.41.x robot refuses the new code {code!r}")
            for code in sorted(set(is_) & set(was)):
                if is_[code] != was[code]:
                    out.append(f"cloud_protocol.ERROR_CODES[{code!r}]: retry {was[code]} is now {is_[code]}")
        elif is_ != was:
            out.append(f"cloud_protocol.{name}: {was!r} is now {is_!r}")
    server = rec.server_routes(tree.read(rec.SERVER_CORE))
    robot_statuses = set(doc["robot_statuses"])
    for route, statuses in doc["server"]["routes"].items():
        if route.split(" ", 1)[1] not in doc["robot_uses"]:
            continue
        if route not in server["routes"]:
            out.append(f"Modal server: {route} is no longer routed")
            continue
        for status in sorted(set(statuses) & robot_statuses - set(server["routes"][route])):
            out.append(f"Modal server: {route} no longer answers {status}")
    for code, status in doc["server"]["status"].items():
        if status in robot_statuses and server["status"].get(code) != status:
            out.append(f"Modal server: error {code!r} answers {server['status'].get(code)} instead of {status}")
    builders = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    for kind, read in doc["answer_keys_read"].items():
        written = _written_keys(builders[f"build_{kind}"]) if f"build_{kind}" in builders else set()
        for key in read["header"]:
            if key not in written:
                out.append(f"{kind}: main's build_{kind} no longer writes {key!r}, which the 2.41.x robot reads")
    engine = next(n for n in ast.parse(tree.read(CHUNK_ENGINE)).body
                  if isinstance(n, ast.FunctionDef) and n.name == "validate_model_dir")
    summary = set()
    for value in rec._returns(engine):
        if isinstance(value, ast.Dict):
            summary |= {k.value for k in value.keys if isinstance(k, ast.Constant)}
    for key in doc["answer_keys_read"]["ready"]["policy"]:
        if key not in summary:
            out.append(f"ready: the policy summary no longer carries {key!r}, which the 2.41.x robot reads")
    out += rpc_problems(tree, doc["anon_rpcs"])
    return out


def frame_problems(tree) -> list[str]:
    """The recorded frames through main's cloud_protocol (runs it: numpy)."""
    doc = fixture("cloud_inference.json")
    protocol = rec.load_module("main_cloud_protocol", tree.read(rec.CLOUD_PROTOCOL), rec.CLOUD_PROTOCOL)
    out = []
    for kind, frame in doc["frames"].items():
        try:
            got = rec.decoded_fields(protocol, kind, bytes.fromhex(frame["hex"]))
        except protocol.ProtocolError as exc:
            out.append(f"{kind}: main refuses the 2.41.x frame ({exc})")
            continue
        if got != {"header": frame["header"], "parsed": frame["parsed"]}:
            out.append(f"{kind}: main decodes it to {got}, not {frame['header']} / {frame['parsed']}")
    version = doc["frames"]["hello"]["header"]["v"]
    if version not in tuple(protocol.SERVER_ACCEPTS):
        out.append(f"SERVER_ACCEPTS {protocol.SERVER_ACCEPTS} no longer holds the 2.41.x robot's v{version}")
    return out


_FN_EVENT = re.compile(r"\b(CREATE(?:\s+OR\s+REPLACE)?\s+FUNCTION|DROP\s+FUNCTION(?:\s+IF\s+EXISTS)?)"
                       r"\s+(?:public\.)?(\w+)\s*\(", re.I)


def _param_names(sql: str, start: int) -> list[str]:
    depth, i = 1, start
    while depth:
        depth += {"(": 1, ")": -1}.get(sql[i], 0)
        i += 1
    params, part, depth = [], "", 0
    for ch in sql[start:i - 1] + ",":
        if ch == "," and depth == 0:
            words = part.split()
            if words and words[0].upper() in ("IN", "OUT", "INOUT", "VARIADIC"):
                words = words[1:]
            if words:
                params.append(words[0])
            part = ""
            continue
        depth += {"(": 1, ")": -1}.get(ch, 0)
        part += ch
    return params


def migration_functions(tree) -> dict[str, list[str] | None]:
    """{function: its parameter names, or None once dropped} after every migration."""
    state: dict[str, list[str] | None] = {}
    for name in tree.listdir(rec.MIGRATIONS):
        if not name.endswith(".sql"):
            continue
        sql = re.sub(r"--[^\n]*", "", tree.read(f"{rec.MIGRATIONS}/{name}"))
        for m in _FN_EVENT.finditer(sql):
            state[m.group(2)] = _param_names(sql, m.end()) if m.group(1).upper().startswith("CREATE") else None
    return state


def rpc_problems(tree, rpcs: dict) -> list[str]:
    functions = migration_functions(tree)
    granted = {e["function"].split("(")[0]: e["roles"]
               for e in json.loads(tree.read(rec.ALLOWLIST))["functions"]}
    out = []
    for rpc, args in rpcs.items():
        params = functions.get(rpc)
        if params is None:
            out.append(f"{rpc}: not in main's migrations (the deployed Modal container calls it)")
            continue
        for arg in args:
            if arg not in params:
                out.append(f"{rpc}: no argument {arg!r} any more")
        if "anon" not in granted.get(f"public.{rpc}", []):
            out.append(f"{rpc}: no longer granted to anon")
    return out


def supabase_problems(tree) -> list[str]:
    doc = fixture("supabase_reads.json")
    reads = {e["table"]: set(e["columns"]) for e in json.loads(tree.read(rec.ALLOWLIST))["reads"]
             if "authenticated" in e["roles"]}
    out = []
    for column in doc["trainings_live_columns"]:
        if column not in reads.get("public.trainings", set()):
            out.append(f"trainings.{column}: LIVE_COLUMNS reads it, the allowlist no longer grants it")
    for channel in doc["realtime_channels"]:
        table, column = f"public.{channel['table']}", channel["filter_column"]
        if column not in reads.get(table, set()):
            out.append(f"{table}.{column}: a Realtime channel filters on it, no longer granted")
    return out


def open_problems(problems: list[str], deliberate: dict | None = None) -> list[str]:
    """The problems no reviewed exception covers."""
    deliberate = DELIBERATE_CHANGES if deliberate is None else deliberate
    return [p for p in problems if p not in deliberate]


def stale_exceptions(problems: list[str], deliberate: dict | None = None) -> list[str]:
    """Reviewed exceptions that match no problem any more."""
    deliberate = DELIBERATE_CHANGES if deliberate is None else deliberate
    return sorted(set(deliberate) - set(problems))


# ── The tests ───────────────────────────────────────────────────────────────

class MainServesTheTwoFortyOneClients(unittest.TestCase):
    def test_every_recorded_route_is_still_served(self):
        self.assertEqual(open_problems(api_problems(rec.DiskTree())), [])
        routes = fixture("cloud_api.json")["routes"]
        self.assertEqual(sum(r["listed"] == "any_origin" for r in routes), 40)
        self.assertIn(("GET", "/version", "public_read"), {(r["method"], r["path"], r["listed"]) for r in routes})
        self.assertIn(("POST", "/pi/tickets/redeem", "server_to_server"),
                      {(r["method"], r["path"], r["listed"]) for r in routes})

    def test_the_protocol_and_the_modal_server_are_the_tags(self):
        self.assertEqual(open_problems(protocol_problems(rec.DiskTree())), [])

    def test_the_recorded_frames_still_decode(self):
        _require_numpy(self)
        self.assertEqual(open_problems(frame_problems(rec.DiskTree())), [])

    def test_the_recorded_columns_are_still_granted(self):
        self.assertEqual(open_problems(supabase_problems(rec.DiskTree())), [])

    def test_the_fixtures_unite_every_two_forty_one_tag(self):
        """D7 (CI-3): every v2.41.* tag, so a PC still on an older 2.41.x keeps
        working; the servers are the newest tag's. With the tags checked out
        (not in CI) a tag the fixtures do not name fails until it is recorded."""
        local = rec.two_forty_one_tags()
        for name in rec.FIXTURE_NAMES:
            with self.subTest(fixture=name):
                doc = fixture(name)
                self.assertIn("tags", doc, "the fixture names the tags it unites")
                tags = doc["tags"]
                self.assertEqual(tags, sorted(set(tags), key=rec.tag_order))
                self.assertTrue({f"v2.41.{n}" for n in range(10)} <= set(tags), tags)
                self.assertTrue(doc["about"].startswith(f"Recorded from {', '.join(tags)}"), doc["about"])
                self.assertIn(f"the servers of {tags[-1]}", doc["about"])
                if local:
                    self.assertEqual(tags, local, "a v2.41.* tag is not recorded: run the tool, then --check")

    def test_the_fixture_files_are_pinned(self):
        """Byte for byte, line endings aside: a Windows checkout with
        core.autocrlf writes CRLF, which the recorder's own comparison (text
        mode) ignores too."""
        self.assertEqual(set(FIXTURE_SHA256), set(rec.FIXTURE_NAMES))
        for name, digest in FIXTURE_SHA256.items():
            with self.subTest(fixture=name):
                data = (rec.FIXTURES / name).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)

    def test_the_clients_were_recorded_from_their_code(self):
        """The client half (verification round R1, CI-2): each route names the
        2.41.x files that call it and what they send and read."""
        routes = {(r["method"], r["path"]): r for r in fixture("cloud_api.json")["routes"]}
        for route in routes.values():
            with self.subTest(route=(route["method"], route["path"])):
                self.assertTrue(route["clients"], "every recorded route has a 2.41.x caller")
        version = routes[("GET", "/version")]
        self.assertEqual({c.split(":", 1)[0] for c in version["clients"]}, {"gui", "pi_agent", "spa"})
        self.assertTrue({"version", "download_url", "pi_agent_sha256", "legal_impressum_url"}
                        <= set(version["client_reads"]))
        redeem = routes[("POST", "/pi/tickets/redeem")]
        self.assertEqual(redeem["client_body"], ["pi_id", "ticket"])
        self.assertEqual(redeem["client_reads"], ["role", "session_max_s", "user_id"])
        self.assertIn(401, redeem["client_statuses"])
        self.assertEqual(routes[("GET", "/workflows/{workflow_id}/versions")]["client_query"], {"limit": 20})
        self.assertIn("hint", routes[("GET", "/me/hf-token")]["client_reads"])
        # Review MINOR-2: the start dialog adds both keys by assignment after the literal.
        self.assertEqual(routes[("POST", "/trainings/start")]["client_body"],
                         ["dataset_name", "idempotency_key", "model_type", "steps_auto", "training_params"])
        self.assertIn("gpu_not_started", fixture("cloud_api.json")["client_codes"])
        inference = fixture("cloud_inference.json")
        self.assertTrue({"HELLO_PATH", "INFER_PATH", "BYE_PATH", "CLOUD_BASE_URL", "CONNECT_AUTH_HEADER",
                         "EDGE_AUTH_HEADER", "CONN_HEADER"} <= set(inference["robot_uses"]))
        self.assertIn(204, inference["server"]["routes"]["POST BYE_PATH"])

    def test_the_exception_list_is_reviewed_and_current(self):
        problems = (api_problems(rec.DiskTree()) + protocol_problems(rec.DiskTree())
                    + supabase_problems(rec.DiskTree()))
        self.assertEqual(stale_exceptions(problems), [], "an exception that matches no problem is stale")
        for problem, reason in DELIBERATE_CHANGES.items():
            with self.subTest(problem=problem):
                self.assertGreaterEqual(len(reason.strip()), 30, "name the owner decision behind it")

    def test_an_exception_covers_exactly_its_problem(self):
        rel = rec.API_ROUTES + "/pi_tickets.py"
        text = (REPO / rel).read_text(encoding="utf-8")
        tree = rec.DiskTree(overrides={rel: text.replace('"expires_in": pi_tickets.TICKET_TTL_S', '"ttl": 60', 1)})
        problems = api_problems(tree)
        gone = "POST /pi/tickets answer.expires_in: gone"
        self.assertIn(gone, problems)
        allowed = {gone: "owner decision 2026-12-xx (example): no 2.41.x client reads expires_in"}
        self.assertEqual(open_problems(problems, allowed), [p for p in problems if p != gone])
        self.assertEqual(stale_exceptions(api_problems(rec.DiskTree()), allowed), [gone])


class _Mutation(unittest.TestCase):
    def _patched(self, rel: str, old: str, new: str, count: int = -1) -> "rec.DiskTree":
        text = (REPO / rel).read_text(encoding="utf-8")
        self.assertGreaterEqual(text.count(old), 1, f"the anchor is in {rel}")
        return rec.DiskTree(overrides={rel: text.replace(old, new, count)})

    def _assert_named(self, problems: list, needle: str):
        self.assertTrue(any(needle in p for p in problems), f"{needle!r} not in {problems}")


class TheReviewersMutationsTurnItRed(_Mutation):
    """Verification round R1 (CI-2): six fleet-breaking edits the first contract
    missed. Each patches a copy of one source file of main."""

    def test_m1_the_infer_path_renamed(self):
        tree = self._patched(rec.CLOUD_PROTOCOL, "INFER_PATH = '/v1/infer'", "INFER_PATH = '/v2/infer'")
        self._assert_named(protocol_problems(tree), "cloud_protocol.INFER_PATH")

    def test_m2_a_new_required_query_parameter(self):
        tree = self._patched(rec.API_ROUTES + "/training.py",
                             "async def list_trainings(user=Depends(get_current_user)):",
                             "async def list_trainings(scope: str, user=Depends(get_current_user)):")
        self._assert_named(api_problems(tree), "GET /trainings/list: requires the new query parameter 'scope'")

    def test_m2b_the_workflows_list_limit_narrowed(self):
        tree = self._patched(rec.API_ROUTES + "/workflows.py",
                             "limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT)",
                             "limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=5)")
        self._assert_named(api_problems(tree), "GET /workflows: query 'limit' le 500 is narrowed to 5")

    def test_m2c_the_versions_limit_refuses_what_the_page_sends(self):
        tree = self._patched(rec.API_ROUTES + "/workflows.py",
                             "limit: int = Query(default=20, ge=1, le=100)",
                             "limit: int = Query(default=10, ge=1, le=10)")
        self._assert_named(api_problems(tree), "GET /workflows/{workflow_id}/versions: refuses the query limit=20")

    def test_m3_the_gpu_not_started_code_renamed(self):
        tree = self._patched(rec.API_ROUTES + "/inference.py", 'GPU_NOT_STARTED_CODE = "gpu_not_started"',
                             'GPU_NOT_STARTED_CODE = "gpu_not_ready"')
        self._assert_named(api_problems(tree), "code 'gpu_not_started'")

    def test_m4_hint_dropped_from_one_branch(self):
        tree = self._patched(rec.API_ROUTES + "/hf_token.py", '            "hint": row["token_hint"],\n', "", 1)
        self._assert_named(api_problems(tree), "GET /me/hf-token answer.hint: no longer in every answer")


class ATwoFortyOneClientBreaks(_Mutation):
    """Each further edit a 2.41.x client would not survive turns the contract red."""

    def test_a_renamed_version_key(self):
        tree = self._patched(rec.API_ROUTES + "/version.py", '        "pi_agent_sha256": _resolve_pi_agent_sha256(),\n',
                             '        "pi_agent_hash": _resolve_pi_agent_sha256(),\n')
        self.assertIn("GET /version answer.pi_agent_sha256: gone", api_problems(tree))

    def test_a_dropped_response_key(self):
        tree = self._patched(rec.API_ROUTES + "/pi_tickets.py",
                             '{"ticket": ticket, "expires_in": pi_tickets.TICKET_TTL_S}', '{"ticket": ticket}')
        self.assertIn("POST /pi/tickets answer.expires_in: gone", api_problems(tree))
        tree = self._patched(rec.API_ROUTES + "/training.py", "    status_note: str | None = None\n", "")
        self.assertIn("GET /trainings/list answer[].status_note: gone", api_problems(tree))

    def test_a_route_off_the_any_origin_list(self):
        tree = self._patched(rec.API_MAIN, '    ("GET", "/me/group-members"),\n', "")
        self.assertIn("GET /me/group-members: no longer on _ANY_ORIGIN_BEARER_ROUTES "
                      "(a Pi's SPA fails its preflight)", api_problems(tree))

    def test_a_changed_hello_decoding(self):
        _require_numpy(self)
        tree = self._patched(rec.CLOUD_PROTOCOL, "return {'v': v, 'conn_id': conn_id}",
                             "return {'v': v, 'conn': conn_id}")
        problems = frame_problems(tree)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("hello: main decodes it to"), problems)

    def test_a_revoked_live_column(self):
        allowlist = json.loads((REPO / rec.ALLOWLIST).read_text(encoding="utf-8"))
        (trainings,) = [e for e in allowlist["reads"] if e["table"] == "public.trainings"]
        trainings["columns"].remove("status_note")
        tree = rec.DiskTree(overrides={rec.ALLOWLIST: json.dumps(allowlist)})
        self.assertEqual(supabase_problems(tree),
                         ["trainings.status_note: LIVE_COLUMNS reads it, the allowlist no longer grants it"])

    def test_a_new_required_body_key_and_a_dropped_rpc_argument(self):
        tree = self._patched(rec.API_ROUTES + "/training.py",
                             "class CancelTrainingRequest(BaseModel):\n",
                             "class CancelTrainingRequest(BaseModel):\n    reason: str\n")
        self.assertIn("POST /trainings/cancel: now requires body key 'reason'", api_problems(tree))
        mig = next(f"{rec.MIGRATIONS}/{n}" for n in sorted(os.listdir(REPO / rec.MIGRATIONS)) if "_048_" in n)
        tree = self._patched(mig, "public.inference_session_peek(p_token TEXT, p_modal_session_id TEXT)",
                             "public.inference_session_peek(p_token TEXT, p_session TEXT)")
        self.assertIn("inference_session_peek: no argument 'p_modal_session_id' any more",
                      rpc_problems(tree, fixture("cloud_inference.json")["anon_rpcs"]))

    def test_a_body_key_the_client_sends_no_longer_read(self):
        tree = self._patched(rec.API_ROUTES + "/pi_tickets.py", 'body.get("pi_id")', 'body.get("pi")')
        self.assertIn("POST /pi/tickets/redeem: no longer reads body key 'pi_id'", api_problems(tree))

    def test_a_body_key_a_client_assigns_no_longer_read(self):
        """Review MINOR-2: a 2.41.11 student's start sends ``steps_auto`` by
        assignment; a main that dropped it would silently train the fallback
        step count."""
        tree = self._patched(rec.API_ROUTES + "/training.py", "    steps_auto: bool = False\n", "", 1)
        self.assertIn("POST /trainings/start: no longer reads body key 'steps_auto'", api_problems(tree))

    def test_a_status_a_client_branches_on_no_longer_answered(self):
        # The Pi agent reads 401 from the redeem as „the cloud judged the ticket";
        # a 404 makes it „could not ask" and the login loops.
        tree = self._patched(rec.API_ROUTES + "/pi_tickets.py", "status_code=401,", "status_code=404,", 1)
        self._assert_named(api_problems(tree), "POST /pi/tickets/redeem: no longer answers 401")

    def test_a_tightened_or_rekeyed_rate_limit(self):
        tree = self._patched(rec.API_MAIN, '("POST", "/pi/tickets/redeem", 600, 60.0)',
                             '("POST", "/pi/tickets/redeem", 60, 60.0)')
        self._assert_named(api_problems(tree), "POST /pi/tickets/redeem: rate limit 600/60.0s is tightened to 60/60.0s")
        tree = self._patched(rec.API_MAIN, '("GET", "/me/group-members", 30, 60.0)',
                             '("GET", "/me/group-members", 30, 600.0)')
        self._assert_named(api_problems(tree), "GET /me/group-members: rate limit 30/60.0s is tightened")
        tree = self._patched(rec.API_MAIN, '"/inference/",', "", 1)
        self._assert_named(api_problems(tree), "POST /inference/sessions: its rate limit is keyed per client address")

    def test_a_cors_header_no_longer_allowed(self):
        tree = self._patched(rec.API_MAIN, 'allow_headers=["Content-Type", "Authorization"]',
                             'allow_headers=["Authorization"]')
        self.assertIn("CORS allow_headers: no longer allows ['content-type']", api_problems(tree))

    def test_a_new_inference_error_code_or_a_lost_bye_status(self):
        tree = self._patched(rec.CLOUD_PROTOCOL, "'internal': True,", "'internal': True, 'busy': True,")
        self._assert_named(protocol_problems(tree), "the 2.41.x robot refuses the new code 'busy'")
        tree = self._patched(rec.SERVER_CORE, "        return Response(status_code=204)\n\n    @app.post(P.PREFETCH_PATH)",
                             "        return Response(status_code=200)\n\n    @app.post(P.PREFETCH_PATH)")
        self._assert_named(protocol_problems(tree), "Modal server: POST BYE_PATH no longer answers 204")
        tree = self._patched(rec.CLOUD_PROTOCOL, "CONNECT_AUTH_HEADER = 'Authorization'",
                             "CONNECT_AUTH_HEADER = 'X-Connect'")
        self._assert_named(protocol_problems(tree), "cloud_protocol.CONNECT_AUTH_HEADER")


class TheRecorderReadsTheBodyAClientSends(unittest.TestCase):
    """``js_calls`` on a module of its own: a body bound to a variable is its
    literal plus every key assigned to it before the call (review MINOR-2)."""

    @staticmethod
    def _body(source: str, route: str = "/trainings/start") -> list | None:
        (call,) = [c for c in rec.js_calls(source) if c["route"] == route]
        return call["body"]

    def test_keys_assigned_after_the_literal_are_sent(self):
        source = """
const STEPS_KEY = 'steps_from_constant';
export async function startCloudTraining(accessToken, { datasetName, idempotencyKey, stepsAuto }) {
  const body = {
    dataset_name: datasetName,
    training_params: {},
  };
  if (idempotencyKey) body.idempotency_key = idempotencyKey;
  if (stepsAuto) body.steps_auto = true;
  body['quoted_single'] = 1;
  body["quoted_double"] = 2;
  body[`quoted_template`] = 3;
  body[STEPS_KEY] = 4;
  body.compound ??= 5;
  Object.assign(body, { assigned: 6, 'assigned_quoted': 7 });
  return apiRequest('/trainings/start', 'POST', accessToken, body);
}
"""
        self.assertEqual(self._body(source), sorted([
            "assigned", "assigned_quoted", "compound", "dataset_name", "idempotency_key", "quoted_double",
            "quoted_single", "quoted_template", "steps_auto", "steps_from_constant", "training_params"]))

    def test_reads_comparisons_nested_writes_and_later_writes_add_nothing(self):
        source = """
export async function startCloudTraining(accessToken, other) {
  const body = { dataset_name: 'x' };
  if (body.dataset_name === 'y' || body.dataset_name == 'z' || body.n >= 1 || body.n != 2) return null;
  body.training_params.steps = 3;
  body['training_params'].seed = 4;
  somebody.not_this = 5;
  other.body.not_that = 6;
  const answer = apiRequest('/trainings/start', 'POST', accessToken, body);
  body.after_the_call = 7;
  return answer;
}
"""
        self.assertEqual(self._body(source), ["dataset_name"])

    def test_the_fetch_shape_reads_the_same_way(self):
        source = """
export async function mint(accessToken, piId, extra) {
  const payload = { pi_id: piId };
  if (extra) payload.extra = extra;
  return fetch(`${CLOUD_API_URL}/pi/tickets`, { method: 'POST', body: JSON.stringify(payload) });
}
"""
        self.assertEqual(self._body(source, "/pi/tickets"), ["extra", "pi_id"])

    def test_a_key_the_recorder_cannot_read_stops_the_recording(self):
        computed = """
export async function startCloudTraining(accessToken, name) {
  const body = { dataset_name: 'x' };
  body[name] = true;
  return apiRequest('/trainings/start', 'POST', accessToken, body);
}
"""
        with self.assertRaisesRegex(rec.Unresolved, r"body\[name\]"):
            rec.js_calls(computed)
        merged = computed.replace("body[name] = true;", "Object.assign(body, defaults);")
        with self.assertRaisesRegex(rec.Unresolved, "Object.assign"):
            rec.js_calls(merged)

    def test_the_start_dialog_the_review_named(self):
        """The real ``startCloudTraining`` (main's copy; v2.41.11's is the same
        file): both keys are assigned, neither is in the literal."""
        source = (REPO / rec.SPA_SRC / "services" / "cloudTrainingApi.js").read_text(encoding="utf-8")
        body = self._body(source)
        self.assertIn("steps_auto", body)
        self.assertIn("idempotency_key", body)


class TheRecordingUnitesEveryTag(_Mutation):
    """The union rule (owner decision D7, review CI-3), on two working trees:
    an „older tag" patched in memory, then the newest. The clients of every
    tree count together; the servers are the newest tree's alone."""

    REDEEM = ("POST", "/pi/tickets/redeem")

    def _route(self, doc: dict, key: tuple) -> dict:
        return next(r for r in doc["routes"] if (r["method"], r["path"]) == key)

    def test_a_status_only_an_older_client_branches_on_is_kept(self):
        rel = "robotis_ai_setup/pi_agent/pi_auth.py"
        text = (REPO / rel).read_text(encoding="utf-8")
        older = rec.DiskTree(overrides={rel: text + "\n\ndef _older_probe(status):\n    return status == 418\n"})
        newest = rec.DiskTree()
        self.assertNotIn(418, self._route(rec.record_cloud_api([newest]), self.REDEEM)["client_statuses"])
        united = rec.record_cloud_api([older, newest])
        self.assertIn(418, self._route(united, self.REDEEM)["client_statuses"])

    def test_the_servers_are_the_newest_trees(self):
        older = self._patched(rec.API_MAIN, '("POST", "/pi/tickets/redeem", 600, 60.0)',
                              '("POST", "/pi/tickets/redeem", 60, 60.0)')
        newest = rec.DiskTree()
        self.assertEqual(self._route(rec.record_cloud_api([older, newest]), self.REDEEM)["rate_limit"]["rule"]["limit"],
                         600)
        self.assertEqual(self._route(rec.record_cloud_api([newest, older]), self.REDEEM)["rate_limit"]["rule"]["limit"],
                         60)

    def test_two_values_of_one_query_cannot_be_united(self):
        older = self._patched(rec.SPA_SRC + "/services/workflowApi.js",
                              "listWorkflowVersions(accessToken, workflowId, limit = 20)",
                              "listWorkflowVersions(accessToken, workflowId, limit = 10)")
        with self.assertRaisesRegex(rec.Unresolved, "query limit"):
            rec.record_cloud_api([older, rec.DiskTree()])

    def test_a_route_only_an_older_tag_lists_must_still_be_declared(self):
        older = self._patched(rec.API_MAIN, '    ("GET", "/me/group-members"),\n',
                              '    ("GET", "/me/group-members"),\n    ("GET", "/me/retired-route"),\n')
        with self.assertRaisesRegex(rec.Unresolved, "GET /me/retired-route"):
            rec.record_cloud_api([older, rec.DiskTree()])

    def test_the_live_columns_of_every_tag_count(self):
        older = self._patched(rec.LIVE_COLUMNS_HOOK, "export const LIVE_COLUMNS =\n  'id,",
                              "export const LIVE_COLUMNS =\n  'retired_column,id,")
        columns = rec.record_supabase_reads([older, rec.DiskTree()])["trainings_live_columns"]
        self.assertEqual(columns[-1], "retired_column")
        self.assertEqual(columns[:-1], rec.record_supabase_reads([rec.DiskTree()])["trainings_live_columns"])

    def test_two_robots_with_another_protocol_constant_cannot_be_united(self):
        _require_numpy(self)
        older = self._patched(rec.CLOUD_PROTOCOL, "INFER_PATH = '/v1/infer'", "INFER_PATH = '/v0/infer'")
        with self.assertRaisesRegex(rec.Unresolved, "INFER_PATH"):
            rec.record_cloud_inference([older, rec.DiskTree()])
        newest = rec.DiskTree()
        self.assertNotIn("HEALTH_PATH", rec.record_cloud_inference([newest])["robot_uses"])
        uses_older = self._patched(rec.CLOUD_CLIENT, "cloud_protocol.INFER_PATH, frame",
                                   "cloud_protocol.INFER_PATH or cloud_protocol.HEALTH_PATH, frame", 1)
        united = rec.record_cloud_inference([uses_older, newest])
        self.assertIn("HEALTH_PATH", united["robot_uses"])
        self.assertEqual(united["server"], rec.record_cloud_inference([newest])["server"])


if __name__ == "__main__":
    unittest.main()
