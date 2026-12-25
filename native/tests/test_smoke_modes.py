# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder smoke's two runtimes, read from its source (spec C, C4-05b acceptance 2).

The recorder smoke (``reference_paths.RECORD_FSM_SMOKE``) runs on the ROS image's rclpy, as ``release/2.41``'s
images run it, or with ``EDUBOTICS_SMOKE_RUNTIME=native`` on the native app's compatibility runtime
(``smokes/test_recorder_and_daten_smokes.py`` runs that mode on both legs). The two modes differ in the two
shutdown scenarios alone: under ROS the launch's SIGINT and SIGTERM stop the recording child, under the runtime the
robot tier's control channel does, with ``shutdown`` or its end (Appendix 1 R14). Read from the source, so it holds
on every interpreter (``depsfree``):

* without the variable ``main()`` runs today's scenarios in today's order: 17 (spec C's revision 7 counted 16,
  before ``hard_kill_after_resume`` joined on 2026-12-11); with it the same list with exactly the two signal
  scenarios replaced, in place, by the two control scenarios, every kept scenario run by the same expression;
* no kept scenario changed, and the shutdown scenarios keep today's child and today's on-disk assertions: each is
  held to its ``ast.unparse`` text at ``5dc691c3`` (the same text on Python 3.12, 3.13 and 3.14), the shutdown
  scenario with its native branches folded away; a deliberate change re-pins it here, with its reason: C5-00
  re-pinned ``frame_drop_rerecord``, whose hevc encoder is ``record_profiles.new_encoder('hevc')``, because LeRobot
  0.6.1 takes an ``rgb_encoder`` where 0.5.1 takes ``vcodec`` (there it is still ``{'vcodec': 'hevc'}``);
* the shim is installed before the first ROS or server import, an unknown value of the variable is refused, and the
  mode reaches nothing but its preamble, ``main()``, the shutdown scenario and the script's entry;
* the run tests take each smoke's own verdicts, so a smoke whose verdict code is weakened (a ``check`` that never
  fails) would pass them with a broken stop: every statement of both smokes is pinned. The recorder smoke whole, as
  its native run was proven with, and without the variable, every ``NATIVE`` branch folded to its ROS arm and the
  native-only statements dropped, equal to the script at ``5dc691c3`` but for that encoder and its import; the Daten
  smoke, which runs unchanged, equal to its text at ``5dc691c3`` but for C5-00's two lines (``DEFAULT_FEATURES``'
  import on both LeRobots, the second session's ``resume()``), C5-05's layout and C5-06's one scenario.
"""

from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

SMOKE = Path(reference_paths.abspath(reference_paths.RECORD_FSM_SMOKE))
DATEN_SCRIPT = Path(reference_paths.abspath(reference_paths.DATEN_SMOKE))
VARIABLE = "EDUBOTICS_SMOKE_RUNTIME"

# main()'s scenarios at 5dc691c3, in order.
TODAY = [
    "finish_in_warmup", "finish_under_1s", "skip_then_keep", "discard_then_finish", "redo_then_keep",
    "normal_episode", "slot_sampler_take", "grid_rule_take", "record_rule_resume_refused",
    "multitask_next_first_warmup", "source_gap_redo", "official_discard_timing", "queued_finish_during_discard",
    "frame_drop_rerecord", "shutdown_sigint_after_two_episodes", "shutdown_sigterm_after_two_episodes",
    "hard_kill_after_resume",
]
# The signal scenario -> the control scenario that takes its place, and how each is run.
SWAPS = {
    "shutdown_sigint_after_two_episodes": "shutdown_control_after_two_episodes",
    "shutdown_sigterm_after_two_episodes": "shutdown_parent_gone_after_two_episodes",
}
RUNNERS = {
    "shutdown_sigint_after_two_episodes": "_shutdown_scenario('SIGINT')",
    "shutdown_sigterm_after_two_episodes": "_shutdown_scenario('SIGTERM')",
    "shutdown_control_after_two_episodes": "_shutdown_scenario('shutdown')",
    "shutdown_parent_gone_after_two_episodes": "_shutdown_scenario('parent_gone')",
}
# sha256 of ast.unparse of each function at 5dc691c3: the kept scenarios, the shutdown child, and the shutdown
# scenario seen without the variable (every ``if NATIVE:`` folded to its ``else``). C5-05 changed three by exactly
# this: ``folder_of(dm)`` for the dataset's folder and ``*GENERATIONS`` at the end of a child's arguments
# (record_rule_resume_refused, hard_kill_after_resume, _shutdown_scenario).
PINNED = {
    "finish_in_warmup": "09870fcdb7c7a98ab6be192ac2a417567a9ff7628730a5145d8f485be3b15640",
    "finish_under_1s": "930bccb794fb4ff0a017246cae3187d3bbac9b115de7a596ebed11588e0ce2e7",
    "skip_then_keep": "89604a5c7d1bf3d4b51638f02789302545086b203bde1d8126fbba8fa3454f30",
    "discard_then_finish": "48eee91be9eeda5c1b7c596becce6cb0ce955d9afde48767cdb8e94bea5bdebe",
    "redo_then_keep": "1c91534ab843abc3b2e541ab9d77223e950a21a5e682b848e9761f2c4430ad3b",
    "normal_episode": "a8f0652ae4acb2fe1a5e9539eca7ace56122839ca9a50195ac0cf510fb964231",
    "slot_sampler_take": "978da7ced24efb3b5a94f6eb285f6f6cf29f1c50e5453d417e459d235d02c447",
    "grid_rule_take": "c5af67a39cd58b7add6d617a20186766a7bd30c586873cbf514bb6a6af689af5",
    "record_rule_resume_refused": "3d3311fd24b230b0cb40f72516f9aa0b1959c3015b6e8b94399a15868a1e217c",
    "multitask_next_first_warmup": "566021ae8381162adeac56b9695c87ce9a167ce0a720ff3aa1b03b0bf61d5b03",
    "source_gap_redo": "97edf3d4bab7e9ae6438c823ae81d297755f0b21b2fd6d8cd6e98b4a76f46ed7",
    "official_discard_timing": "75732a2eb0f27336cb1d7dde0033de37ecc95a31c9c71f06bd28fe2878fe841d",
    "queued_finish_during_discard": "e82121864df1eff2cfc7ae73c2153e708a10bbd12ea9a98d83cf729f9e5fe999",
    "frame_drop_rerecord": "3097cc93e4c8854eedbde0d4fbb1f1b9f34d124c03af73d2515e1e511561d68c",
    "hard_kill_after_resume": "63d42d8bf456d0e880d00b9a6a86674ee2e2d6d81e3e057e8495332c5b30373d",
    "shutdown_child": "a03dba6c065a2c9fec366e76072416ad58ee2547d33c49bb976bfd1ddb7c8047",
    "_shutdown_scenario": "cb8415e99967021522572fc39a8bec397f9e17f112835145de9e2bf474a17ea9",
}
# The shutdown scenarios' on-disk assertions at 5dc691c3, which the control scenarios share (acceptance 3).
ON_DISK = "731429c3dfe65363e717445b6c7b9a5ba3a1680e2b0baa737b20255fe56b636b"
# sha256 of ast.unparse of whole modules: the recorder smoke as its native run was proven with, the same script
# without the variable and without its docstring, and the Daten smoke, each as C5-00 (LeRobot 0.6.1) and C5-05
# (`--generations`) changed them and as both its runs were proven with; the Daten smoke also with C5-06's scenario
# (`private_sync`, the token in memory), every other statement as it was. 2026-12-24: „Reparieren“ names the episodes it
# leaves out, so its two results have ``left_out``; nothing else, run in both layouts. 2026-12-25: a merge also returns how
# many takes several datasets had, so its count is the first of two; nothing else, run in both layouts (GitHub, run
# 51754367037, the native stack on Linux).
WHOLE_SCRIPT = "6eabfb27949471895a5129226cc443e16dcad1bb63aa2f7a870abd5075849650"
ROS_VIEW = "8c8c4601981506f9124bb8e835f5ef6025fae5c64b42f8e5fe4b64242fd6990b"
DATEN_UNCHANGED = "0a589defcc873270f5847fa66c50359e6b8ea08ce56b84817ef241951d64725b"
# The recorder smoke's top-level statements that exist for the native mode alone, by ``_label``.
NATIVE_ONLY = ("SMOKE_RUNTIME", "if SMOKE_RUNTIME not in ('', 'native')", "NATIVE", "CONTROL_FLAG",
               "_start_like_the_robot_tier")
# Where the mode may be read: the module's preamble and entry, and these functions.
MODE_FUNCTIONS = {"main", "_shutdown_scenario"}
ROS_NAMES = ("physical_ai_interfaces", "physical_ai_server", "rclpy")


def _tree() -> ast.Module:
    return ast.parse(SMOKE.read_text(encoding="utf-8"))


def _digest(node: ast.AST) -> str:
    return hashlib.sha256(ast.unparse(node).encode("utf-8")).hexdigest()


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(found) == 1, f"{SMOKE.name} defines {name} {len(found)} times"
    return found[0]


def _is_mode(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "NATIVE"


def _is_scenario_call(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "scenario"


def _runs(tree: ast.Module, native: bool) -> list[tuple[str, ast.expr]]:
    """``(name, runner)`` of every ``scenario(name, runner)`` that ``main()`` calls in that mode, in order. An
    ``if NATIVE:`` chooses its branch; a scenario call in any other form is one this reader cannot follow."""
    found = []

    def walk(statements):
        for statement in statements:
            if isinstance(statement, ast.If) and _is_mode(statement.test):
                walk(statement.body if native else statement.orelse)
            elif isinstance(statement, ast.Expr) and _is_scenario_call(statement.value):
                call = statement.value
                assert len(call.args) == 2 and not call.keywords and isinstance(call.args[0], ast.Constant), \
                    ast.unparse(call)
                found.append((call.args[0].value, call.args[1]))
            else:
                assert not any(map(_is_scenario_call, ast.walk(statement))), \
                    f"main() runs a scenario in a form this test cannot read: {ast.unparse(statement)[:200]}"

    walk(_function(tree, "main").body)
    return found


def _false_without_the_variable(statement: ast.AST) -> bool:
    """An ``if NATIVE:``, or an ``if NATIVE and …:``: a branch only the native mode takes."""
    if not isinstance(statement, ast.If):
        return False
    test = statement.test
    return _is_mode(test) or (isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And)
                              and any(map(_is_mode, test.values)))


class _FoldTheMode(ast.NodeTransformer):
    """Every ``if NATIVE …: … else: …`` replaced by its ``else`` statements: the code without the variable."""

    def generic_visit(self, node):
        super().generic_visit(node)
        for field, value in ast.iter_fields(node):
            if isinstance(value, list) and any(map(_false_without_the_variable, value)):
                folded = []
                for item in value:
                    folded.extend(item.orelse if _false_without_the_variable(item) else [item])
                setattr(node, field, folded)
        return node


def _without_the_variable(node: ast.AST) -> ast.AST:
    return _FoldTheMode().visit(copy.deepcopy(node))


def _label(statement: ast.stmt) -> str:
    """A top-level statement's name: a definition's, an assignment's target, an ``if``'s test, else its text."""
    if isinstance(statement, (ast.FunctionDef, ast.ClassDef)):
        return statement.name
    if isinstance(statement, ast.Assign):
        return ", ".join(map(ast.unparse, statement.targets))
    if isinstance(statement, ast.If):
        return f"if {ast.unparse(statement.test)}"
    return ast.unparse(statement).splitlines()[0]


def _without_docstring(tree: ast.Module) -> ast.Module:
    body = tree.body[1:] if ast.get_docstring(tree, clean=False) is not None else tree.body
    return ast.Module(body=body, type_ignores=[])


def _ros_view(tree: ast.Module) -> ast.Module:
    """The script as the ROS images run it: no docstring, the native-only statements dropped (each exactly once at
    the top level), every native branch folded away."""
    labels = [_label(statement) for statement in tree.body]
    assert all(labels.count(label) == 1 for label in NATIVE_ONLY), \
        {label: labels.count(label) for label in NATIVE_ONLY}
    kept = [statement for statement in _without_docstring(tree).body if _label(statement) not in NATIVE_ONLY]
    return _without_the_variable(ast.Module(body=kept, type_ignores=[]))


def _shutdown_body(tree: ast.Module) -> ast.FunctionDef:
    inner = [node for node in _function(tree, "_shutdown_scenario").body if isinstance(node, ast.FunctionDef)]
    assert [node.name for node in inner] == ["body"], [node.name for node in inner]
    return inner[0]


@pytest.mark.depsfree
def test_without_the_variable_the_scenarios_are_todays():
    tree = _tree()
    ros = _runs(tree, native=False)
    assert [name for name, _ in ros] == TODAY
    for name, runner in ros:
        if name in RUNNERS:
            assert ast.unparse(runner) == RUNNERS[name], name
        else:
            assert isinstance(runner, ast.Name) and runner.id == name, ast.unparse(runner)


@pytest.mark.depsfree
def test_native_mode_swaps_exactly_the_two_shutdown_scenarios():
    tree = _tree()
    ros, native = _runs(tree, native=False), _runs(tree, native=True)
    assert [name for name, _ in native] == [SWAPS.get(name, name) for name in TODAY]
    for (ros_name, ros_runner), (name, runner) in zip(ros, native):
        if ros_name in SWAPS:
            assert ast.unparse(runner) == RUNNERS[name], name
        else:
            assert name == ros_name and ast.dump(runner) == ast.dump(ros_runner), name


@pytest.mark.depsfree
def test_no_kept_scenario_and_neither_shutdown_child_nor_its_assertions_changed():
    """Each kept scenario, the shutdown child (the native child runs it unchanged, as the robot tier runs the node's
    ``main()``) and the shutdown scenario without the variable are today's; the on-disk assertions are one statement
    of the scenario's body, outside every ``if NATIVE:``, so both stops of each mode reach the same ones."""
    tree = _tree()
    kept = {runner.id for name, runner in _runs(tree, native=False) if name not in SWAPS}
    assert kept == set(PINNED) - {"shutdown_child", "_shutdown_scenario"}
    changed = {}
    for name, pinned in PINNED.items():
        function = _function(tree, name)
        actual = _digest(_without_the_variable(function) if name == "_shutdown_scenario" else function)
        if actual != pinned:
            changed[name] = actual
    assert not changed, f"changed against 5dc691c3 (re-pin only on purpose): {changed}"
    passed = [statement for statement in _shutdown_body(tree).body if isinstance(statement, ast.Assign)
              and [getattr(target, "id", None) for target in statement.targets] == ["passed"]]
    assert len(passed) == 1 and _digest(passed[0]) == ON_DISK, [ast.unparse(p) for p in passed]


@pytest.mark.depsfree
def test_every_statement_of_the_recorder_smoke_is_the_one_its_native_run_was_proven_with():
    """Both modes, every statement: the verdict code (``check``, ``scenario``, ``Session``, the constants), the native
    start (``_start_like_the_robot_tier``) and the entry. The run test believes the script's own verdicts, so a
    weakened harness passes it with a broken runtime (the verifier's MA4: a ``check`` printing ``[OK]`` for every
    verdict passed it while the end of the control channel no longer stopped the child)."""
    actual = _digest(_tree())
    assert actual == WHOLE_SCRIPT, (f"{SMOKE.name} is not the script its native run was proven with: run it on the "
                                    f"native stack, then re-pin WHOLE_SCRIPT on purpose with the reason ({actual})")


@pytest.mark.depsfree
def test_without_the_variable_the_recorder_smoke_is_the_script_at_5dc691c3():
    """What the ROS images run: every ``if NATIVE …`` folded to its ``else``, the native-only statements dropped. Every
    shared statement is therefore today's, the verdict code included, and the ROS arms of the two modes' branches
    too."""
    actual = _digest(_ros_view(_tree()))
    assert actual == ROS_VIEW, (f"without the variable {SMOKE.name} is no longer the script at 5dc691c3, which "
                                f"release/2.41's images run: re-pin ROS_VIEW only on purpose with the reason ({actual})")


@pytest.mark.depsfree
def test_the_daten_smoke_is_unchanged():
    """Its run test believes its JSON line, so every statement is held to the text its two runs were proven with: a
    weakened ``check`` cannot pass a broken engine. C5-08 may change it only for a Windows primitive its run proves
    necessary, and re-pins it then."""
    actual = _digest(ast.parse(DATEN_SCRIPT.read_text(encoding="utf-8")))
    assert actual == DATEN_UNCHANGED, (f"{DATEN_SCRIPT.name} is not the script its runs were proven with: run "
                                       f"it in both layouts, then re-pin it on purpose with the reason ({actual})")


@pytest.mark.depsfree
def test_the_control_scenarios_start_and_stop_the_child_as_the_station_does():
    """The native arms of the shutdown scenario: the child started like the robot tier, ``shutdown`` sent for the
    one stop and the channel closed for the other; and the native child attaches its end of the channel, for the
    node today's child creates, before it runs that child unchanged."""
    tree = _tree()
    arms = [statement for statement in _shutdown_body(tree).body
            if isinstance(statement, ast.If) and _is_mode(statement.test)]
    assert [(ast.unparse(arm.body), ast.unparse(arm.orelse)) for arm in arms] == [
        ("proc, control = _start_like_the_robot_tier(name, env)",
         "proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), SHUTDOWN_CHILD_FLAG, name, *GENERATIONS], "
         "stdout=subprocess.PIPE, text=True, env=env)"),
        ("if sig_name == 'shutdown':\n    control.send('shutdown')\nelse:\n    control.close()",
         "proc.send_signal(getattr(signal, sig_name))"),
    ]
    (node,) = [ast.literal_eval(call.args[0]) for call in ast.walk(_function(tree, "shutdown_child"))
               if isinstance(call, ast.Call) and ast.unparse(call.func) == "rclpy.create_node"]
    (entry,) = [statement for statement in tree.body if isinstance(statement, ast.If)
                and ast.unparse(statement.test) == "__name__ == '__main__'"]
    (native,) = [statement for statement in entry.body if isinstance(statement, ast.If)
                 and isinstance(statement.test, ast.BoolOp) and _is_mode(statement.test.values[0])]
    assert [ast.unparse(statement) for statement in native.body] == [
        "from edubotics_robot.control import Control",
        f"Control.from_handle(int(sys.argv[4])).attach({node!r})",
        "sys.exit(shutdown_child(sys.argv[2]))",
    ]


@pytest.mark.depsfree
def test_the_shim_is_installed_before_the_first_ros_import_and_an_unknown_mode_is_refused():
    tree = _tree()
    lines = [ast.unparse(statement) for statement in tree.body]
    reading = lines.index(f"SMOKE_RUNTIME = os.environ.get('{VARIABLE}', '')")
    refusal = next(i for i, statement in enumerate(tree.body) if isinstance(statement, ast.If)
                   and ast.unparse(statement.test) == "SMOKE_RUNTIME not in ('', 'native')")
    assert isinstance(tree.body[refusal].body[0], ast.Expr) \
        and ast.unparse(tree.body[refusal].body[0].value).startswith("sys.exit(")
    mode = lines.index("NATIVE = SMOKE_RUNTIME == 'native'")
    (install,) = [i for i, statement in enumerate(tree.body) if isinstance(statement, ast.If)
                  and _is_mode(statement.test) and "bootstrap.install()" in ast.unparse(statement)]
    assert reading < refusal < mode < install

    def names_ros(statement) -> bool:
        modules = [alias.name for alias in statement.names] if isinstance(statement, ast.Import) else \
            [statement.module or ""] if isinstance(statement, ast.ImportFrom) else []
        return any(module.split(".")[0] in ROS_NAMES for module in modules)

    first_ros = min(i for i, statement in enumerate(tree.body) if names_ros(statement))
    assert install < first_ros, (install, first_ros)
    assert {ast.unparse(statement) for statement in tree.body if names_ros(statement)} >= {
        "from physical_ai_interfaces.msg import TaskInfo",
        "from physical_ai_server.data_processing import data_manager as dm_module"}


@pytest.mark.depsfree
def test_the_mode_reaches_only_its_preamble_main_the_shutdown_scenario_and_the_entry():
    tree = _tree()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name not in MODE_FUNCTIONS:
            for inner in ast.walk(node):
                assert not (isinstance(inner, ast.Name) and inner.id in ("NATIVE", "SMOKE_RUNTIME")), \
                    f"{node.name} reads the mode"
                assert not (isinstance(inner, ast.Constant) and inner.value == VARIABLE), \
                    f"{node.name} reads {VARIABLE}"
    reads = [node for node in ast.walk(tree) if isinstance(node, ast.Constant) and node.value == VARIABLE]
    assert len(reads) == 1, "the variable is read in one place, the preamble"
