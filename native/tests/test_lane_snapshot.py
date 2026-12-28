# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's callback groups, the snapshot engine step 2's lane table is held to (spec C, C4-05 acceptance 6; C7-09).

``native/tests/tools/dump_lane_table.py`` dumps, by AST, every service, timer, subscription and guard condition of
the server package with its callback group; ``native/tests/fixtures/lane_table_step1.json`` is the snapshot. The
dump must equal it, find every factory call the source text has, and refuse a form it cannot classify; and the
snapshot must name the node's default group where Appendix 1 R1-R3 rest on it: the cloud start and stop services,
``/task/command`` and the inference timer serialise in it (R1), the collision one-shots (R2) and the two 25 Hz
samplers (R3) never overlap a default-group service.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path, PurePosixPath
import re
import sys
import textwrap

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "tools"))
import dump_lane_table as lanes  # noqa: E402

FIXTURE = json.loads(lanes.FIXTURE.read_text(encoding="utf-8"))
NODE_FILE = Path(lanes.reference_paths.abspath(lanes.reference_paths.SERVER_NODE))
DEFAULT_GROUP = {"group": "default"}
FACTORY_TEXT = re.compile(r"\b(create_service|create_timer|create_subscription|create_guard_condition|set_timer)\s*\(")


def _entry(kind: str, callback: str) -> dict:
    found = [e for e in FIXTURE["entries"] if e["kind"] == kind and e["callback"] == callback]
    assert len(found) == 1, (kind, callback, found)
    return found[0]


@pytest.mark.depsfree
def test_the_dumped_table_equals_the_snapshot():
    assert lanes.dump() == FIXTURE


@pytest.mark.depsfree
def test_the_snapshot_names_the_default_group_where_r1_to_r3_rest_on_it():
    for callback, name in (("self.start_cloud_inference_callback", "/edubotics/cloud_inference/start"),
                           ("self.cloud_inference_stop_callback", "/edubotics/cloud_inference/stop"),
                           ("self.user_interaction_callback", "/task/command")):
        entry = _entry("service", callback)
        assert (entry["node"], entry["value"], entry["group"]) == ("self", name, DEFAULT_GROUP)
    # The inference timer: the 'inference' operation mode's timer, which only the 'collection' mode moves out of
    # the default group; the cloud start sets that mode before it creates the timer.
    timer = _entry("timer_manager", "timer_callback or self.timer_callback_dict[self.operation_mode]")
    assert timer["target"] == "self.operation_mode"
    assert timer["group"] == {"if": "self.operation_mode == 'collection'",
                              "then": {"group": "self._record_cb_group", "kind": "MutuallyExclusiveCallbackGroup"},
                              "else": DEFAULT_GROUP}
    start = next(n for n in ast.walk(ast.parse(NODE_FILE.read_text(encoding="utf-8")))
                 if isinstance(n, ast.FunctionDef) and n.name == "start_cloud_inference_callback")
    statements = [ast.unparse(n) for n in ast.walk(start) if isinstance(n, (ast.Assign, ast.Expr))]
    mode = statements.index("self.operation_mode = 'inference'")
    assert any(text.startswith("self.init_robot_control_parameters_from_user_task(") for text in statements[mode:])
    for callback in ("self._manual_record_sample", "self._leader_teach_sample"):
        sampler = _entry("timer", callback)
        assert (sampler["target"], sampler["group"]) == ("1.0 / _MANUAL_RECORD_FPS", DEFAULT_GROUP)
    node_constants = lanes._constants(ast.parse(NODE_FILE.read_text(encoding="utf-8")))
    assert node_constants["_MANUAL_RECORD_FPS"] == 25
    monitor = PurePosixPath(lanes.reference_paths.COLLISION_MONITOR).relative_to(
        lanes.reference_paths.SERVER_PACKAGE).as_posix()
    for callback in ("self._on_relax_timer", "self._on_glide_timer", "self._on_resync_complete"):
        one_shot = _entry("timer", callback)
        assert (one_shot["file"], one_shot["group"]) == (monitor, DEFAULT_GROUP)


def _code_lines(source: str) -> list[str]:
    """The source's lines with comments and string literals (docstrings included) blanked."""
    lines = source.splitlines()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for number in range(node.lineno, node.end_lineno + 1):
                line = lines[number - 1]
                start = node.col_offset if number == node.lineno else 0
                end = node.end_col_offset if number == node.end_lineno else len(line)
                lines[number - 1] = line[:start] + " " * (end - start) + line[end:]
    return [line.split("#", 1)[0] for line in lines]


@pytest.mark.depsfree
def test_the_dump_finds_every_factory_call_of_the_source_text():
    """An independent count: every ``create_service(`` / ``create_timer(`` / ``create_subscription(`` /
    ``create_guard_condition(`` / ``set_timer(`` in the code text (``def`` lines aside) is a call the dump walks; and
    the entries are those calls, the looped service table counted row by row."""
    groups = lanes._attribute_groups()
    total_sites, total_rows = 0, 0
    for path in sorted(lanes.PACKAGE.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = [line for line in _code_lines(path.read_text(encoding="utf-8")) if not line.lstrip().startswith("def ")]
        textual = sum(len(FACTORY_TEXT.findall(line)) for line in text)
        table = lanes.FileTable(path, groups)
        assert len(table.calls()) == textual, path.name
        total_sites += textual
        total_rows += sum(len(table.expansions(call)) for call in table.calls())
    assert total_rows == len(FIXTURE["entries"])
    assert total_sites < total_rows                                  # the service table was expanded


def _table(source: str, tmp_path: Path, monkeypatch) -> list[dict]:
    package = tmp_path / lanes.PACKAGE_NAME
    package.mkdir(exist_ok=True)
    path = package / "node.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    monkeypatch.setattr(lanes, "PACKAGE", package)
    return lanes.FileTable(path, lanes._attribute_groups()).entries()


@pytest.mark.depsfree
@pytest.mark.parametrize("source, message", [
    ("class N:\n    def f(self, names):\n        for entry in names:\n            a, b, c = entry\n"
     "            self.create_service(a, b, c)\n", "cannot expand"),
    ("class N:\n    def f(self):\n        self.create_timer(1.0, self.cb, **self.groups())\n", "no method"),
    ("class N:\n    def g(self):\n        return {}\n    def f(self):\n"
     "        self.create_timer(1.0, self.cb, **self.g())\n", "conditional dict"),
    ("class N:\n    def f(self):\n        self.create_timer(1.0)\n", "without a callback"),
])
def test_a_form_the_dump_cannot_classify_stops_it(source, message, tmp_path, monkeypatch):
    with pytest.raises(lanes.DumpError, match=message):
        _table(source, tmp_path, monkeypatch)


@pytest.mark.depsfree
def test_the_dump_classifies_each_group_form(tmp_path, monkeypatch):
    entries = _table("""
        from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
        TOPIC = '/t'
        class N:
            def setup(self):
                self._g = ReentrantCallbackGroup()
                self.create_subscription(M, TOPIC, self.a, 10)
                self.create_timer(0.5, self.b, MutuallyExclusiveCallbackGroup())
                self.create_service(S, '/s', self.c, callback_group=self._g)
                self.create_timer(1.0, self.d, callback_group=(self._g if self.mode == 'x' else None))
                rows = [('/u', S, self.e), ('/v', S, self.f, self._g)]
                for entry in rows:
                    if len(entry) == 4:
                        name, kind, callback, group = entry
                        self.create_service(kind, name, callback, callback_group=group)
                    else:
                        name, kind, callback = entry
                        self.create_service(kind, name, callback)
    """, tmp_path, monkeypatch)
    by_callback = {e["callback"]: (e["value"], e["group"]) for e in entries}
    reentrant = {"group": "self._g", "kind": "ReentrantCallbackGroup"}
    assert by_callback == {
        "self.a": ("/t", DEFAULT_GROUP), "self.b": (0.5, {"group": "own", "kind": "MutuallyExclusiveCallbackGroup"}),
        "self.c": ("/s", reentrant),
        "self.d": (1.0, {"if": "self.mode == 'x'", "then": reentrant, "else": DEFAULT_GROUP}),
        "self.e": ("/u", DEFAULT_GROUP), "self.f": ("/v", reentrant)}
