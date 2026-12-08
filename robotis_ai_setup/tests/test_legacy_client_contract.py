# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""`main`'s cloud keeps serving the 2.41.x clients (spec C, C4-00, item 9).

From C4-00 on every merge to `main` deploys the cloud API (W2) while the
Windows GUIs, the robots and the Pis stay on `release/2.41`. The fixtures in
`fixtures/legacy_client_241/` were recorded from the tag the branch was cut
from (`v2.41.9`) by `tools/record_legacy_client_contract.py`; this test holds
`main` to them with the tool's own extraction:

* every recorded route is still declared and still listed where the tag listed
  it (the any-origin list a Pi's SPA needs, `/version` public);
* no recorded response key is gone or changed its JSON type, and every body
  key the tag's API read is still read, with no new key required;
* the trajectory robot-profile tags keep their widths;
* `main`'s `cloud_protocol` decodes the recorded hello, obs and bye frames to
  the recorded fields, `SERVER_ACCEPTS` holds their version, and `main`'s
  server still writes every answer key the 2.41.x robot reads;
* every anon RPC the tag's Modal container calls still exists in `main`'s
  migrations with every argument, granted to anon;
* `LIVE_COLUMNS` and the Realtime filter columns are still granted
  (`supabase/request_role_allowlist.json`).

Each `ATwoFortyOneClientBreaks` test patches a copy of one source file and
proves the check turns red. `/version` is also checked on the executed
handler (`cloud_training_api/app/tests/test_legacy_version_keys.py`).
Re-recording is a deliberate act: `--check` against the tag must stay clean.
"""

from __future__ import annotations

import ast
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

CHUNK_ENGINE = "physical_ai_tools/physical_ai_server/physical_ai_server/inference/chunk_engine.py"
IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"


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

def answer_problems(recorded: dict, current: dict, where: str) -> list[str]:
    """A recorded answer shape against main's: every key still there, every
    known type unchanged (an unknown recorded type checks presence only)."""
    if recorded["types"] == ["any"]:
        return []
    if current["types"] != recorded["types"]:
        return [f"{where}: was {recorded['types']}, is {current['types']}"]
    out = []
    if "keys" in recorded:
        keys = current.get("keys")
        if keys is None:
            return [f"{where}: its keys can no longer be read"]
        for key, shape in recorded["keys"].items():
            if key not in keys:
                out.append(f"{where}.{key}: gone")
            else:
                out += answer_problems(shape, keys[key], f"{where}.{key}")
    if "items" in recorded:
        if "items" not in current:
            return out + [f"{where}[]: its items can no longer be read"]
        out += answer_problems(recorded["items"], current["items"], f"{where}[]")
    return out


def accepts_problems(recorded: dict, current: dict, where: str) -> list[str]:
    """A recorded body field against main's: main still accepts every type the
    tag accepted (widening is fine, narrowing is not)."""
    if "any" in recorded["types"] or "any" in current["types"]:
        return []
    missing = sorted(set(recorded["types"]) - set(current["types"]))
    return [f"{where}: no longer accepts {missing}"] if missing else []


def request_problems(recorded: dict | None, current: dict | None, where: str) -> list[str]:
    if recorded is None:
        if current and current["source"] == "model" and any(f["required"] for f in current["fields"].values()):
            return [f"{where}: requires a body a 2.41.x client does not send"]
        return []
    if current is None:
        return [f"{where}: no longer reads its body"]
    rec_keys = recorded.get("fields") or {k: None for k in recorded.get("keys", [])}
    cur_keys = current.get("fields") or {k: None for k in current.get("keys", [])}
    out = []
    for key, field in rec_keys.items():
        if key not in cur_keys:
            out.append(f"{where}: no longer reads body key {key!r}")
        elif field is not None and cur_keys[key] is not None:
            out += accepts_problems(field["shape"], cur_keys[key]["shape"], f"{where} body.{key}")
    if current["source"] == "model":
        for key, field in current["fields"].items():
            was = recorded.get("fields", {}).get(key)
            if field["required"] and not (was and was["required"]):
                out.append(f"{where}: now requires body key {key!r}")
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
        out += answer_problems(route["response"], response, f"{where} answer")
        out += request_problems(route["request"], request, where)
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


def inference_problems(tree) -> list[str]:
    doc = fixture("cloud_inference.json")
    source = tree.read(rec.CLOUD_PROTOCOL)
    protocol = rec.load_module("main_cloud_protocol", source, rec.CLOUD_PROTOCOL)
    out = []
    for kind, frame in doc["frames"].items():
        raw = bytes.fromhex(frame["hex"])
        try:
            got = rec.decoded_fields(protocol, kind, raw)
        except protocol.ProtocolError as exc:
            out.append(f"{kind}: main refuses the 2.41.x frame ({exc})")
            continue
        if got != {"header": frame["header"], "parsed": frame["parsed"]}:
            out.append(f"{kind}: main decodes it to {got}, not {frame['header']} / {frame['parsed']}")
    version = doc["frames"]["hello"]["header"]["v"]
    if version not in tuple(protocol.SERVER_ACCEPTS):
        out.append(f"SERVER_ACCEPTS {protocol.SERVER_ACCEPTS} no longer holds the 2.41.x robot's v{version}")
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


# ── The tests ───────────────────────────────────────────────────────────────

class MainServesTheTwoFortyOneClients(unittest.TestCase):
    def test_every_recorded_route_is_still_served(self):
        self.assertEqual(api_problems(rec.DiskTree()), [])
        routes = fixture("cloud_api.json")["routes"]
        self.assertEqual(sum(r["listed"] == "any_origin" for r in routes), 40)
        self.assertIn(("GET", "/version", "public_read"), {(r["method"], r["path"], r["listed"]) for r in routes})
        self.assertIn(("POST", "/pi/tickets/redeem", "server_to_server"),
                      {(r["method"], r["path"], r["listed"]) for r in routes})

    def test_the_recorded_frames_still_decode_and_their_answers_are_still_written(self):
        _require_numpy(self)
        self.assertEqual(inference_problems(rec.DiskTree()), [])

    def test_the_recorded_columns_are_still_granted(self):
        self.assertEqual(supabase_problems(rec.DiskTree()), [])

    def test_the_fixtures_name_their_tag(self):
        for name in rec.FIXTURE_NAMES:
            with self.subTest(fixture=name):
                self.assertTrue(fixture(name)["about"].startswith("Recorded from v2.41.9"))


class ATwoFortyOneClientBreaks(unittest.TestCase):
    """Each edit a 2.41.x client would not survive turns the contract red."""

    def _patched(self, rel: str, old: str, new: str) -> "rec.DiskTree":
        text = (REPO / rel).read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, f"the anchor in {rel} must be unique")
        return rec.DiskTree(overrides={rel: text.replace(old, new, 1)})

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
        problems = inference_problems(tree)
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


if __name__ == "__main__":
    unittest.main()
