"""Lockstep between the code runner and the server package it talks to
(deps-free, AST-only — the server package needs numpy/ROS, the runner ships
in another image; neither side can import the other).

What is fenced:

  * every number in ``robot_api.RpcLimits`` — ``MAX_CALLS_PER_S``, ``BURST``,
    ``PERCEPTION_MAX_PER_S``, ``PERCEPTION_BURST``, ``MAX_FRAME_BYTES`` AND
    ``CONTROL_MAX_FRAME_BYTES`` — against ``runner_limits.py``;
  * the code-project caps, ``RUN_TOKEN_RE`` and ``PAUSED_MAX_LOCALS`` (the
    supervisor re-validates the ``start`` envelope; the hook bounds the
    locals it sends) against the same file;
  * the three stdout bounds against ``code_rpc.py``, the burst also against
    ``handlers/output.py::OUTPUT_BURST_LOG``;
  * the live values' and the breakpoint's value bounds, the stand-in for a
    value with no room, the runner's pace and the server's „skipped" answer
    in ``lib/edubotics_debug.py`` against ``robot_api.py`` — and the server's
    per-frame caps are DERIVED from those same numbers, so the runner's worst
    case fits them by construction (review round 2, mi4);
  * the frame encoder: the supervisor's ``encode_frame_body`` is the SAME
    ``json.dumps(obj, ensure_ascii=False, separators=(',', ':'))`` call as
    ``code_rpc.encode_frame_body``'s, keyword for keyword — a project whose
    bytes the cap counted must be the bytes on the wire (R2-3);
  * the exit report: the keys ``student_main.classify_exception`` returns
    are exactly ``code_rpc._EXIT_INFO_KEYS``, and every ``kind`` it assigns
    is in ``code_errors_de.ERROR_KINDS`` (plus ``'ok'``);
  * the student process's environment: the names the stub reads are the
    names the runner sets, and Windows adds exactly the four a contained
    process needs (spec C, C6-02);
  * the control vocabulary: every ``ev`` ``code_program.py`` sends is one the
    supervisor dispatches, and every ``ev`` it awaits is one the supervisor
    emits.
"""

import ast
import pathlib
import unittest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_RUNNER = _REPO_ROOT / 'robotis_ai_setup' / 'docker' / 'code_runner' / 'runner'
_WORKFLOW = _REPO_ROOT / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server' / 'workflow'
_LIMITS = _RUNNER / 'runner_limits.py'
_SUPERVISOR = _RUNNER / 'supervisor.py'
_STUDENT_MAIN = _RUNNER / 'student_main.py'
_STUB = _RUNNER / 'lib' / 'robot.py'
_DEBUG = _RUNNER / 'lib' / 'edubotics_debug.py'
_ROBOT_API = _WORKFLOW / 'robot_api.py'
_CODE_RPC = _WORKFLOW / 'code_rpc.py'
_CODE_PROGRAM = _WORKFLOW / 'code_program.py'
_CODE_ERRORS = _WORKFLOW / 'code_errors_de.py'
_OUTPUT = _WORKFLOW / 'handlers' / 'output.py'


def _tree(path):
    return ast.parse(path.read_text(encoding='utf-8'), filename=str(path))


def _module_constants(tree):
    """``NAME = <literal>`` at module level → value (tuples/dicts included)."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue
    return out


def _class_defaults(tree, cls):
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            return {item.target.id: ast.literal_eval(item.value) for item in node.body
                    if isinstance(item, ast.AnnAssign) and item.value is not None}
    raise AssertionError(f'{cls} not found')


def _function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'{name} not found')


def _dumps_call(fn):
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == 'json.dumps']
    assert len(calls) == 1, ast.unparse(fn)
    return calls[0]


def _string_constants_in(node):
    return {n.value for n in ast.walk(node) if isinstance(n, ast.Constant)
            and isinstance(n.value, str)}


def _assigned_value(tree, name):
    """The AST node assigned to a module-level ``NAME = …`` (any shape)."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name:
            return node.value
    raise AssertionError(f'{name} not found')


class RpcLimitsTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (_LIMITS, _ROBOT_API, _CODE_RPC):
            assert path.is_file(), path
        cls.runner = _module_constants(_tree(_LIMITS))
        cls.api_tree = _tree(_ROBOT_API)
        cls.api = _module_constants(cls.api_tree)
        cls.rpc = _module_constants(_tree(_CODE_RPC))

    def test_every_RpcLimits_number_is_the_same_in_runner_limits(self):
        limits = _class_defaults(self.api_tree, 'RpcLimits')
        self.assertEqual(set(limits), {'MAX_CALLS_PER_S', 'BURST', 'PERCEPTION_MAX_PER_S',
                                       'PERCEPTION_BURST', 'MAX_FRAME_BYTES',
                                       'CONTROL_MAX_FRAME_BYTES'})
        for name, value in limits.items():
            self.assertIn(name, self.runner, name)
            self.assertEqual(self.runner[name], value, name)
            self.assertIs(type(self.runner[name]), type(value), name)

    def test_the_project_caps_token_and_locals_bound_are_twins(self):
        for name in ('MAX_CODE_FILES', 'MAX_CODE_FILE_BYTES', 'MAX_CODE_PROJECT_BYTES',
                     'CODE_PATH_RE', 'RUN_TOKEN_RE', 'PAUSED_MAX_LOCALS'):
            self.assertIn(name, self.api, name)
            self.assertEqual(self.runner.get(name), self.api[name], name)

    def test_the_stdout_bounds_are_twins_of_code_rpc(self):
        for name in ('STDOUT_MAX_LINE_BYTES', 'STDOUT_MAX_LINES_PER_S', 'STDOUT_BURST_LINES'):
            self.assertIn(name, self.rpc, name)
            self.assertEqual(self.runner.get(name), self.rpc[name], name)

    def test_the_output_burst_is_the_servers_melde_burst(self):
        """M2: the runner's print() bucket starts as full as the server's
        `ausgabe` bucket, so a burst the runner lets through is one the
        server shows (handlers/output.py::OUTPUT_BURST_LOG)."""
        output = _module_constants(_tree(_OUTPUT))
        self.assertIn('OUTPUT_BURST_LOG', output)
        self.assertEqual(self.runner.get('STDOUT_BURST_LINES'), output['OUTPUT_BURST_LOG'])
        self.assertEqual(self.rpc.get('STDOUT_BURST_LINES'), output['OUTPUT_BURST_LOG'])

    def test_the_generated_stub_carries_the_same_numbers(self):
        stub = _module_constants(_tree(_STUB))
        for name in ('MAX_CALLS_PER_S', 'BURST', 'PERCEPTION_MAX_PER_S',
                     'PERCEPTION_BURST', 'MAX_FRAME_BYTES'):
            self.assertEqual(stub.get(name), self.runner[name], name)


class ShownValueBoundsTwin(unittest.TestCase):
    """The runner renders shown values within robot_api's per-value bounds;
    the server trims a frame only past caps derived from the SAME bounds."""

    _TWINS = ('PAUSED_MAX_LOCALS', 'PAUSED_VALUE_MAX_CHARS', 'LIVE_VALUE_MAX_NODES',
              'LIVE_VALUE_MAX_CHARS', 'SHOWN_TOO_BIG', 'LIVE_VALUES_INTERVAL_S',
              'VARS_REPLY_SKIPPED')

    @classmethod
    def setUpClass(cls):
        cls.api_tree = _tree(_ROBOT_API)
        cls.api = _module_constants(cls.api_tree)
        cls.debug = _module_constants(_tree(_DEBUG))
        cls.rpc = _module_constants(_tree(_CODE_RPC))

    def test_the_runner_uses_robot_apis_numbers(self):
        for name in self._TWINS:
            self.assertIn(name, self.api, name)
            self.assertEqual(self.debug.get(name), self.api[name], name)
        self.assertEqual(self.debug['SHOWN_NAME_MAX_CHARS'], self.rpc['_MAX_NAME_CHARS'])

    def test_the_servers_frame_caps_are_derived_from_them_and_hold_a_full_frame(self):
        derived = {}
        for name in ('SHOWN_FRAME_MAX_NODES', 'SHOWN_FRAME_MAX_CHARS'):
            expr = ast.Expression(_assigned_value(self.api_tree, name))
            derived[name] = eval(compile(expr, name, 'eval'),  # noqa: S307 — our own AST
                                 {'__builtins__': {}, 'max': max}, dict(self.api))
        n = self.api['PAUSED_MAX_LOCALS']
        # A live frame: n values of at most LIVE_VALUE_MAX_NODES / _CHARS.
        self.assertGreaterEqual(derived['SHOWN_FRAME_MAX_NODES'], n * self.api['LIVE_VALUE_MAX_NODES'])
        self.assertGreaterEqual(derived['SHOWN_FRAME_MAX_CHARS'], n * self.api['LIVE_VALUE_MAX_CHARS'])
        # A breakpoint frame: n values of JSON text ≤ PAUSED_VALUE_MAX_CHARS,
        # each node at least two characters of it.
        paused = self.api['PAUSED_VALUE_MAX_CHARS']
        self.assertGreaterEqual(derived['SHOWN_FRAME_MAX_NODES'], n * (paused // 2 + 1))
        self.assertGreaterEqual(derived['SHOWN_FRAME_MAX_CHARS'], n * paused)
        # …and code_rpc imports them rather than picking its own.
        self.assertNotIn('SHOWN_FRAME_MAX_NODES', self.rpc)
        self.assertNotIn('SHOWN_FRAME_MAX_CHARS', self.rpc)

    def test_an_honest_runner_is_never_skipped_by_the_servers_floor(self):
        self.assertGreater(self.api['LIVE_VALUES_INTERVAL_S'], self.api['VARS_MIN_INTERVAL_S'])
        self.assertNotIn('VARS_MIN_INTERVAL_S', self.rpc)


class FrameEncoderTwin(unittest.TestCase):
    def test_the_supervisor_encoder_is_the_servers_call_keyword_for_keyword(self):
        ours = _dumps_call(_function(_tree(_SUPERVISOR), 'encode_frame_body'))
        theirs = _dumps_call(_function(_tree(_CODE_RPC), 'encode_frame_body'))
        self.assertEqual(ast.dump(ours), ast.dump(theirs))
        keywords = {kw.arg: ast.unparse(kw.value) for kw in ours.keywords}
        self.assertEqual(keywords, {'ensure_ascii': 'False', 'separators': "(',', ':')"})

    def test_the_stub_encodes_its_requests_the_same_way(self):
        stub = _tree(_STUB)
        call = None
        for node in ast.walk(stub):
            if isinstance(node, ast.FunctionDef) and node.name == 'call':
                call = _dumps_call(node)
        self.assertIsNotNone(call)
        keywords = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
        self.assertEqual(keywords, {'ensure_ascii': 'False', 'separators': "(',', ':')"})


class ExitReportTwin(unittest.TestCase):
    def test_classify_exception_returns_exactly_the_servers_exit_info_keys(self):
        # `_EXIT_INFO_KEYS = {'kind': (str, 32), …}` — the values name types,
        # so only the KEYS are literal; read them off the dict node.
        table = _assigned_value(_tree(_CODE_RPC), '_EXIT_INFO_KEYS')
        self.assertIsInstance(table, ast.Dict)
        server_keys = {k.value for k in table.keys}
        fn = _function(_tree(_STUDENT_MAIN), 'classify_exception')
        returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return)
                   and isinstance(n.value, ast.Dict)]
        self.assertEqual(len(returns), 1)
        keys = {k.value for k in returns[0].value.keys}
        self.assertEqual(keys, server_keys)

    def test_every_kind_the_launcher_assigns_is_a_server_error_kind(self):
        # `ERROR_KINDS = frozenset({...})` — a call around a set literal.
        node = _assigned_value(_tree(_CODE_ERRORS), 'ERROR_KINDS')
        self.assertIsInstance(node, ast.Call)
        error_kinds = _string_constants_in(node.args[0])
        self.assertGreaterEqual(len(error_kinds), 12)
        fn = _function(_tree(_STUDENT_MAIN), 'classify_exception')
        kinds = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                targets = [ast.unparse(t) for t in node.targets]
                if targets == ['kind'] and isinstance(node.value, ast.Constant):
                    kinds.add(node.value.value)
                if targets == ['(kind, name)'] and isinstance(node.value, ast.Tuple):
                    kinds.add(node.value.elts[0].value)
        self.assertTrue(kinds)
        self.assertLessEqual(kinds, error_kinds, kinds - error_kinds)
        for expected in ('syntax', 'indentation', 'name', 'robot_method', 'import', 'type',
                         'zero_division', 'index', 'recursion', 'memory', 'robot', 'other'):
            self.assertIn(expected, kinds)


class ControlVocabulary(unittest.TestCase):
    def setUp(self):
        self.program = _tree(_CODE_PROGRAM)
        self.supervisor = _tree(_SUPERVISOR)

    def _ev_values_in_dicts(self, tree):
        out = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value == 'ev' \
                            and isinstance(value, ast.Constant):
                        out.add(value.value)
        return out

    def test_every_event_the_server_sends_is_one_the_supervisor_dispatches(self):
        sent = self._ev_values_in_dicts(self.program)
        # The exact vocabulary, so a fourth frame has to be declared here. It
        # read {'start', 'kill'} while `breakpoints` was DOCUMENTED and never
        # sent — the supervisor's branch for it, `Run.set_breakpoints` and the
        # hook's `restart_events()` were all unreachable from the product.
        self.assertEqual(sent, {'start', 'kill', 'breakpoints'})
        handled = set()
        for node in ast.walk(self.supervisor):
            if isinstance(node, ast.Compare) and ast.unparse(node.left) in ('ev', "frame.get('ev')"):
                for comparator in node.comparators:
                    handled |= _string_constants_in(comparator)
        self.assertLessEqual(sent, handled, sent - handled)

    def test_every_event_the_server_awaits_is_one_the_supervisor_emits(self):
        awaited = set()
        for node in ast.walk(self.program):
            if isinstance(node, ast.Set):
                awaited |= _string_constants_in(node)
            if isinstance(node, ast.Compare) and ast.unparse(node.left) in (
                    'ev', "frame.get('ev')", "started.get('ev')"):
                for comparator in node.comparators:
                    awaited |= _string_constants_in(comparator)
        for needed in ('started', 'busy', 'killed', 'exited', 'compile_error', 'stdout'):
            self.assertIn(needed, awaited, f'code_program no longer awaits {needed!r}')
        emitted = self._ev_values_in_dicts(self.supervisor)
        for node in ast.walk(self.supervisor):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == 'self._emit_lines':
                emitted |= _string_constants_in(node)
        self.assertLessEqual(awaited, emitted, awaited - emitted)

    def test_the_exit_report_rides_the_data_socket_as_the_server_reads_it(self):
        # The launcher calls __exit with ONE dict; the server takes args[0].
        # Since review round 5 (md7) the call sits in `finish_run`, which
        # `main` hands the exit report as its `info`.
        tree = _tree(_STUDENT_MAIN)
        fn = _function(tree, 'finish_run')
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                 and ast.unparse(n.func) == 'rpc.call'
                 and n.args and isinstance(n.args[0], ast.Constant)
                 and n.args[0].value == '__exit']
        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.unparse(calls[0].args[1]), '[info]')
        self.assertEqual([a.arg for a in fn.args.args][3], 'info')
        handoffs = [n for n in ast.walk(_function(tree, 'main')) if isinstance(n, ast.Call)
                    and ast.unparse(n.func) == 'finish_run']
        self.assertEqual(len(handoffs), 1)
        self.assertEqual(ast.unparse(handoffs[0].args[3]), 'info')


class StudentEnvironmentLockstep(unittest.TestCase):
    def test_the_stub_reads_the_names_the_runner_sets(self):
        limits, stub = _module_constants(_tree(_LIMITS)), _module_constants(_tree(_STUB))
        self.assertEqual(limits['STUDENT_ENV_NAMES'], (stub['_SOCKET_ENV'], stub['_TOKEN_ENV']))
        java = (_RUNNER / 'java' / 'edubotics' / 'RpcClient.java').read_text(encoding='utf-8')
        for constant, name in zip(('SOCKET_ENV', 'TOKEN_ENV'), limits['STUDENT_ENV_NAMES']):
            self.assertIn(f'static final String {constant} = "{name}";', java)

    def test_windows_adds_what_a_contained_process_needs_and_nothing_else(self):
        assigned = next(node.value for node in _tree(_LIMITS).body if isinstance(node, ast.Assign)
                        and node.targets[0].id == 'STUDENT_ENV_NAMES_WINDOWS')
        self.assertEqual(ast.unparse(assigned), "STUDENT_ENV_NAMES + ('SYSTEMROOT', 'TEMP', 'TMP', 'LOCALAPPDATA')")


if __name__ == '__main__':
    unittest.main()
