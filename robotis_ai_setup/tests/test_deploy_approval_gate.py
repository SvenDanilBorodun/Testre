# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""SA-13 (2026-11-13): every job that changes production waits for a person.

The six jobs that write production (the migration apply and rollback, the two
Railway deploys, the trainer-image variable and W6's update gate) name
``environment: production``; the environment's required reviewers are the
gate (owner setting, docs/deploy/DEPLOY.md section 0). Read as text, stdlib
only: each job block must carry exactly that line, and no other job carries
an environment, so the gated set cannot drift silently either way.

That gate exists only on a public repository or with GitHub Enterprise: on a
private repository under Free, Pro or Team an environment has no required
reviewers (verification round B, VB-02). So, by owner decision (2026-11-15),
the migrations (W1) never run on a push: `MigrationsAreManual` holds
supabase-migrate.yml free of a push trigger and evaluates the gated `if:`
expressions (a small evaluator of GitHub's expression subset) for a push to
main, a release tag, a dispatched release and the „Run workflow" button.
Verification round C (VC-07, VC-11): it also proves that release.yml's call
applies to production for both ways a release arrives (no input of the
caller can make it skip), and that every target other than production, a
rollback included, fails the run loudly instead of skipping or acting on
production.

For the same reason W6, the update gate that tells every Windows PC and Pi
about a release, runs only by hand (launch item E6, owner decision
2026-11-15): `W6IsManual` holds publish-gui-version.yml to workflow_dispatch,
release.yml free of any job that sets the update variables or starts W6, and
the W6 job's order (every check before the Railway CLI is installed, the five
variables in their order, GUI_VERSION last and the only one that redeploys).

Since 2026-11-15 the evaluator refuses a context name it cannot know, a job's
`needs` are evaluated (a skipped need skips the job: VD-03), W2 may never
follow a W1 that failed, and `softening_problems` holds every production write
free of `continue-on-error`, of a checkout of another ref, of a step-level
`if:` on the writing step and of a cancellable concurrency group — each edit a
review's mutations had left green (docs/CLAUDE-CHANGELOG.md, 2026-11-15).
"""

import json
import pathlib
import re
import unittest

_WF = pathlib.Path(__file__).resolve().parents[2] / '.github' / 'workflows'

GATED = {
    ('supabase-migrate.yml', 'apply-production'),
    ('supabase-migrate.yml', 'rollback'),
    ('railway-deploy-cloud-api.yml', 'deploy'),
    ('railway-deploy-teacher-web.yml', 'deploy'),
    ('release.yml', 'trainer-image-var'),
    ('publish-gui-version.yml', 'publish-gui-version'),
}

_JOB_RE = re.compile(r'^  ([A-Za-z0-9_-]+):\n', re.M)


def _jobs(text: str) -> dict:
    body = text[text.index('\njobs:\n') + len('\njobs:\n'):]
    starts = [(m.group(1), m.start()) for m in _JOB_RE.finditer(body)]
    out = {}
    for i, (name, start) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(body)
        out[name] = body[start:end]
    return out


class DeployApprovalGate(unittest.TestCase):
    def test_exactly_the_production_writers_name_the_environment(self):
        found = set()
        for path in sorted(_WF.glob('*.yml')):
            for job, block in _jobs(path.read_text(encoding='utf-8')).items():
                envs = re.findall(r'^    environment:\s*(.+)$', block, re.M)
                if envs:
                    self.assertEqual(envs, ['production'], (path.name, job))
                    found.add((path.name, job))
        self.assertEqual(found, GATED)

    def test_the_runbook_tells_the_owner_to_add_required_reviewers(self):
        doc = (_WF.parents[1] / 'docs' / 'deploy' / 'DEPLOY.md').read_text(encoding='utf-8')
        self.assertIn('## 0. The production approval gate', doc)
        self.assertIn('Required reviewers', doc)
        self.assertIn('named exactly `production`', doc)


# ── W1 is manual (owner decision 2026-11-15, verification round B VB-02) ────
#
# GitHub offers required reviewers on a PRIVATE repository only with
# Enterprise, so the environment above cannot hold a merge's migration for a
# person on Free, Pro or Team. The owner chose: a merge deploys W2 and W3, and
# the database changes only through a release tag (release.yml calls
# supabase-migrate.yml) or the manual „Run workflow" button.

_TOKEN_RE = re.compile(
    r"\s*(?:(\|\||&&|==|!=|!|\(|\)|,)|'((?:[^']|'')*)'|([A-Za-z_][A-Za-z0-9_.-]*))")


def _tokens(expr: str) -> list:
    out, pos = [], 0
    expr = expr.strip()
    while pos < len(expr):
        m = _TOKEN_RE.match(expr, pos)
        if not m or m.end() == pos:
            raise ValueError(f'cannot read the expression at {expr[pos:pos + 20]!r}')
        op, string, name = m.groups()
        if op is not None:
            out.append(('op', op))
        elif string is not None:
            out.append(('str', string.replace("''", "'")))
        else:
            out.append(('name', name))
        pos = m.end()
    return out


def _number(value):
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text == '':
        return 0.0
    try:
        return float(text)
    except ValueError:
        return float('nan')


def _loose_eq(a, b) -> bool:
    """GitHub's `==`: strings case-insensitively, otherwise both as numbers
    (null and '' are both 0, so `null == ''` holds)."""
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    if type(a) is type(b):
        return a == b
    return _number(a) == _number(b)


def _truthy(value) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    if isinstance(value, str):
        return value != ''
    return True


def evaluate(expr: str, context: dict, known=None):
    """A small evaluator for the subset of GitHub's expression language the
    gated `if:` lines use: `||`, `&&`, `!`, `==`, `!=`, parentheses, string
    literals, `null`/`true`/`false`, `startsWith(…)`, `fromJSON(…)`, the status
    functions `always()`/`success()`/`failure()`/`cancelled()` (the needs'
    outcome is `__success__` in the context) and dotted context names.

    With `known` (a set of names), a name that is neither in the context nor
    in `known` is an ERROR, never null (2026-11-15): lenient, a release's
    `if:` that compared `needs.version-preflight.outputs.version == ''` read
    null == '' as true and reported a W1 the release really skipped. Declared
    inputs go in `known`: one the caller never passed is null, as on GitHub."""
    toks = _tokens(expr)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else (None, None)

    def take(kind=None, value=None):
        tok = peek()
        if kind is not None and tok[0] != kind:
            raise ValueError(f'expected {kind}, got {tok}')
        if value is not None and tok[1] != value:
            raise ValueError(f'expected {value!r}, got {tok}')
        pos[0] += 1
        return tok

    def primary():
        kind, value = peek()
        if (kind, value) == ('op', '('):
            take()
            result = or_()
            take('op', ')')
            return result
        if kind == 'str':
            take()
            return value
        if kind == 'name':
            take()
            if value == 'null':
                return None
            if value in ('true', 'false'):
                return value == 'true'
            if peek() == ('op', '('):
                take()
                args = []
                if peek() != ('op', ')'):
                    args.append(or_())
                    while peek() == ('op', ','):
                        take()
                        args.append(or_())
                take('op', ')')
                if value == 'always':
                    return True
                if value in ('success', 'failure', 'cancelled'):
                    ok = context.get('__success__', True)
                    return {'success': ok, 'failure': not ok, 'cancelled': False}[value]
                if value == 'startsWith':
                    hay, needle = (str(a if a is not None else '') for a in args)
                    return hay.lower().startswith(needle.lower())
                if value == 'fromJSON':
                    return json.loads(args[0])
                raise ValueError(f'unknown function {value}')
            if value in context:
                return context[value]
            if known is not None and value not in known:
                raise ValueError(f'unknown context name {value!r}')
            return None
        raise ValueError(f'unexpected token {peek()}')

    # GitHub's precedence, tightest first: ( ), !, == and !=, &&, || (VC-11:
    # `!` binds to its operand, so `!a == b` is `(!a) == b`).
    def unary():
        if peek() == ('op', '!'):
            take()
            return not _truthy(unary())
        return primary()

    def comparison():
        left = unary()
        if peek() in (('op', '=='), ('op', '!=')):
            op = take()[1]
            right = unary()
            same = _loose_eq(left, right)
            return same if op == '==' else not same
        return left

    def and_():
        result = comparison()
        while peek() == ('op', '&&'):
            take()
            right = comparison()
            result = right if _truthy(result) else result
        return result

    def or_():
        result = and_()
        while peek() == ('op', '||'):
            take()
            right = and_()
            result = result if _truthy(result) else right
        return result

    value = or_()
    if pos[0] != len(toks):
        raise ValueError(f'trailing tokens {toks[pos[0]:]}')
    return _truthy(value)


_NO_IF = object()


def _job_if(block: str, default=_NO_IF) -> str:
    """The `if:` of one job block, folded or plain, without `${{ }}`;
    `default` (when given) for a job without one."""
    m = re.search(r'^    if: >-\n((?:      .*\n)+)', block, re.M)
    if m:
        text = ' '.join(line.strip() for line in m.group(1).splitlines())
    else:
        m = re.search(r'^    if: \|\n((?:      .*\n)+)', block, re.M)
        if m:
            text = ' '.join(line.strip() for line in m.group(1).splitlines())
        else:
            m = re.search(r'^    if: (.+)$', block, re.M)
            if not m:
                if default is not _NO_IF:
                    return default
                raise AssertionError('job has no if:')
            text = m.group(1)
    text = text.strip()
    if text.startswith('${{') and text.endswith('}}'):
        text = text[3:-2]
    return text


def _on_block(text: str) -> str:
    m = re.search(r'^on:\n((?:(?:[ #].*)?\n)+)', text, re.M)
    if not m:
        raise AssertionError('no on: block')
    return m.group(1)


_MIGRATE = _WF / 'supabase-migrate.yml'


def _call_input_defaults(migrate_text: str) -> dict:
    """`on.workflow_call.inputs.<name>.default` of the callee, as strings."""
    on = _on_block(migrate_text)
    m = re.search(r'(?m)^  workflow_call:\n((?:(?:    .*|\s*#.*)?\n)+)', on)
    if not m:
        return {}
    defaults, name = {}, None
    for line in m.group(1).splitlines():
        named = re.match(r'^      ([A-Za-z0-9_-]+):\s*$', line)
        if named:
            name = named.group(1)
            continue
        default = re.match(r'^        default:\s*(.+?)\s*$', line)
        if default and name:
            defaults[name] = default.group(1).strip().strip('"').strip("'")
    return defaults


def _declared_inputs(text: str) -> set:
    """`inputs.<name>` of every input the workflow declares (dispatch or call)."""
    on = _on_block(text)
    return {f'inputs.{n}' for n in re.findall(r'(?m)^      ([A-Za-z0-9_-]+):\s*$', on)}


def _needs(block: str) -> list:
    m = re.search(r'(?m)^    needs: \[(.*)\]\s*$', block)
    if m:
        return [n.strip() for n in m.group(1).split(',') if n.strip()]
    m = re.search(r'(?m)^    needs: ([A-Za-z0-9_-]+)\s*$', block)
    return [m.group(1)] if m else []


_STATUS_FN = re.compile(r'\b(always|success|failure|cancelled)\s*\(')


def _if_runs(expr, context: dict, known: set) -> bool:
    """GitHub's rule for a job `if:`: without a status function it is ANDed
    with success() (every need succeeded); `None` is no `if:` at all."""
    if expr is None:
        return context.get('__success__', True)
    if _STATUS_FN.search(expr):
        return evaluate(expr, context, known=known)
    return context.get('__success__', True) and evaluate(expr, context, known=known)


def job_runs(jobs: dict, name: str, context: dict, known: set, _memo=None) -> bool:
    """Whether job `name` runs on the good path (every job that runs succeeds),
    its `needs` evaluated first: a need that is skipped skips it too unless its
    `if:` uses a status function (VD-03: `needs: [validate,
    refuse-unsupported-target]` skipped every release's W1)."""
    memo = {} if _memo is None else _memo
    if name not in memo:
        results = {}
        for need in _needs(jobs[name]):
            if need not in jobs:
                raise ValueError(f'{name} needs an unknown job {need!r}')
            results[need] = 'success' if job_runs(jobs, need, context, known, memo) else 'skipped'
        ctx = dict(context)
        ctx['__success__'] = all(r == 'success' for r in results.values())
        names = set(known)
        for need, result in results.items():
            ctx[f'needs.{need}.result'] = result
        memo[name] = _if_runs(_job_if(jobs[name], default=None), ctx, names)
    return memo[name]


def release_call_problems(release_text: str, migrate_text: str) -> list:
    """Why a release would NOT apply its migrations to production, or [].

    The release's `supabase` job must call supabase-migrate.yml, must run on a
    release tag and on a dispatched release, and may pass no input that makes
    the callee skip apply-production (VC-07): its `with:` is merged over the
    callee's workflow_call defaults and apply-production's `if` is evaluated
    for both ways a release arrives."""
    problems = []
    jobs = _jobs(release_text)
    callers = [name for name, block in jobs.items() if '    uses: ./.github/workflows/supabase-migrate.yml\n' in block]
    if callers != ['supabase']:
        return [f'release.yml calls supabase-migrate.yml from {callers!r}, not exactly the `supabase` job']
    block = jobs['supabase']
    passed = {}
    m = re.search(r'(?m)^    with:\n((?:      .*\n)+)', block)
    if m:
        for line in m.group(1).splitlines():
            kv = re.match(r'^      ([A-Za-z0-9_-]+):\s*(.*?)\s*$', line)
            if not kv:
                problems.append(f'cannot read the `with:` line {line!r}')
                continue
            value = kv.group(2).strip('"').strip("'")
            if '${{' in value:
                problems.append(f'input {kv.group(1)!r} is an expression: a release must pass a literal')
            passed[kv.group(1)] = value
    defaults = _call_input_defaults(migrate_text)
    if 'target' not in defaults:
        problems.append('supabase-migrate.yml declares no workflow_call `target` default')
    unknown = sorted(set(passed) - set(defaults))
    if unknown:
        problems.append(f'release.yml passes inputs the callee does not declare: {unknown}')
    inputs = {**defaults, **passed}
    migrate_jobs = _jobs(migrate_text)
    arrivals = {
        'a release tag': {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.99.0'},
        'a dispatched release': {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main'},
    }
    release_known = _declared_inputs(release_text)
    callee_known = _declared_inputs(migrate_text)
    for label, github in arrivals.items():
        try:
            # release.yml's own inputs: skip_supabase unset; its needs evaluated
            if not job_runs(jobs, 'supabase', dict(github), release_known):
                problems.append(f'{label}: release.yml skips its `supabase` job')
        except ValueError as exc:
            problems.append(f'{label}: release.yml\'s `supabase` job cannot be evaluated: {exc}')
        callee = {**github, **{f'inputs.{k}': v for k, v in inputs.items()}}
        try:
            if not job_runs(migrate_jobs, 'apply-production', callee, callee_known):
                problems.append(f'{label}: apply-production would be skipped')
            if job_runs(migrate_jobs, 'refuse-unsupported-target', callee, callee_known):
                problems.append(f'{label}: the call would be refused')
        except ValueError as exc:
            problems.append(f'{label}: supabase-migrate.yml cannot be evaluated: {exc}')
    return problems


def _with_supabase_inputs(release_text: str, lines) -> str:
    """release.yml with its `supabase` job's `with:` block replaced by `lines`
    (None: no `with:` at all) — one block, never a second `with:` key."""
    uses = '    uses: ./.github/workflows/supabase-migrate.yml\n'
    start = release_text.index('\n  supabase:\n')
    end = release_text.index(uses, start) + len(uses)
    rest = re.sub(r'\A    with:\n(?:      .*\n)+', '', release_text[end:])
    block = '' if lines is None else '    with:\n' + ''.join(f'      {line}\n' for line in lines)
    return release_text[:end] + block + rest

# (what happens, the github/inputs context, does apply-production run?, does rollback run?)
_CASES = [
    ('a push to main (should a push trigger ever come back)',
     {'github.event_name': 'push', 'github.ref': 'refs/heads/main'}, False, False),
    ('a push to another branch',
     {'github.event_name': 'push', 'github.ref': 'refs/heads/feature/x'}, False, False),
    ('a release tag: release.yml calls this file (caller event push, ref the tag)',
     {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.38.0',
      'inputs.target': 'production'}, True, False),
    ('a runner that reports the call itself (event workflow_call)',
     {'github.event_name': 'workflow_call', 'github.ref': 'refs/tags/v2.38.0',
      'inputs.target': 'production'}, True, False),
    ('release.yml dispatched by hand (caller event workflow_dispatch)',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'production'}, True, False),
    ('the „Run workflow" button: apply to production',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'production', 'inputs.rollback_to': '', 'inputs.reason': 'x'}, True, False),
    ('the „Run workflow" button: a rollback',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'production', 'inputs.reason': 'x',
      'inputs.rollback_to': '20261113140000_059_hf_reserved_namespaces_rollback'}, False, True),
    ('the „Run workflow" button: target branch',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'branch', 'inputs.rollback_to': '', 'inputs.reason': 'x'}, False, False),
    # VC-11: a rollback with target branch rolled back PRODUCTION.
    ('the „Run workflow" button: target branch with a rollback',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'branch', 'inputs.reason': 'x',
      'inputs.rollback_to': '20261113140000_059_hf_reserved_namespaces_rollback'}, False, False),
    # VC-07: a release that passed any other target skipped its migrations.
    ('a release tag whose call names another target',
     {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.38.0',
      'inputs.target': 'branch'}, False, False),
    ('a dispatched release whose call names another target',
     {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
      'inputs.target': 'branch'}, False, False),
    ('a pull request',
     {'github.event_name': 'pull_request', 'github.ref': 'refs/pull/7/merge'}, False, False),
]


class MigrationsAreManual(unittest.TestCase):
    def setUp(self):
        self.text = _MIGRATE.read_text(encoding='utf-8')
        self.jobs = _jobs(self.text)

    def test_no_push_trigger(self):
        on = _on_block(self.text)
        triggers = re.findall(r'^  ([a-z_]+):', on, re.M)
        self.assertNotIn('push', triggers,
                         'supabase-migrate.yml must not run on a push: a merge to main never '
                         'applies a migration (owner decision 2026-11-15)')
        # The ways in that stay: the release (workflow_call), the button with its
        # rollback input, and the PR branch preview.
        self.assertEqual(set(triggers), {'pull_request', 'workflow_call', 'workflow_dispatch'})
        self.assertRegex(on, r'(?m)^      rollback_to:\n')

    def test_the_release_still_calls_it(self):
        release = _jobs((_WF / 'release.yml').read_text(encoding='utf-8'))
        self.assertIn('    uses: ./.github/workflows/supabase-migrate.yml\n', release['supabase'])

    # ── VC-07: a release can never skip its migrations in silence ──────────
    def test_the_release_call_applies_to_production(self):
        release = (_WF / 'release.yml').read_text(encoding='utf-8')
        self.assertEqual(release_call_problems(release, self.text), [])

    def test_the_check_has_teeth(self):
        """Negative controls: each mutation that would make a release skip
        its production apply is caught."""
        release = (_WF / 'release.yml').read_text(encoding='utf-8')
        uses = '    uses: ./.github/workflows/supabase-migrate.yml\n'
        mutations = {
            'passes target branch': _with_supabase_inputs(release, ['target: branch']),
            'passes target as an expression': _with_supabase_inputs(release, ['target: ${{ inputs.where }}']),
            'passes an input the callee does not know': _with_supabase_inputs(release, ['skip: true']),
            # 2026-11-15: an unknown name used to read as null and pass
            'skips W1 through a name it cannot know': release.replace(
                "        !fromJSON(inputs.skip_supabase || 'false')\n",
                "        !fromJSON(inputs.skip_supabase || 'false') && needs.version-preflight.outputs.version == ''\n", 1),
            'stops calling it': release.replace(uses, uses.replace('supabase-migrate', 'trainer-image')),
            'skips the job on a tag': release.replace(
                "github.event_name != 'workflow_dispatch' ||", "github.event_name == 'never' &&", 1),
        }
        for label, text in mutations.items():
            with self.subTest(label):
                self.assertNotEqual(text, release, label)
                self.assertNotEqual(release_call_problems(text, self.text), [], label)
        # ...and on the callee's side: a default other than production, judged
        # for a release that relies on the default (VD-03: with an explicit
        # `target: production` the default is never read).
        callee = self.text.replace('        default: "production"\n        type: string',
                                   '        default: "branch"\n        type: string', 1)
        self.assertNotEqual(callee, self.text)
        self.assertNotEqual(release_call_problems(_with_supabase_inputs(release, None), callee), [])
        # ...and on the callee's job graph (VD-03 and the 2026-11-15 review):
        for label, old, new in (
                ('apply-production needs a job that is skipped on the good path',
                 '    needs: [validate]\n    # SA-13', '    needs: [validate, refuse-unsupported-target]\n    # SA-13'),
                ('validate is skipped for a release',
                 '  validate:\n', "  validate:\n    if: github.event_name == 'pull_request'\n")):
            with self.subTest(label):
                mutated = self.text.replace(old, new, 1)
                self.assertNotEqual(mutated, self.text, label)
                self.assertNotEqual(release_call_problems(release, mutated), [], label)

    def test_an_explicit_target_production_is_accepted(self):
        # VD-03: the correct call spelled out must not read as a problem.
        release = (_WF / 'release.yml').read_text(encoding='utf-8')
        explicit = _with_supabase_inputs(release, ['target: production'])
        self.assertIn('    with:\n      target: production\n', explicit)
        self.assertEqual(release_call_problems(explicit, self.text), [])

    def test_any_other_target_fails_the_run_loudly(self):
        expr = _job_if(self.jobs['refuse-unsupported-target'])
        self.assertIn('exit 1', self.jobs['refuse-unsupported-target'])
        for label, context, apply_expected, rollback_expected in _CASES:
            target = context.get('inputs.target')
            loud = context['github.event_name'] != 'pull_request' and target != 'production'
            with self.subTest(label):
                self.assertIs(evaluate(expr, context), loud, label)
                if loud:
                    self.assertFalse(apply_expected or rollback_expected, label)

    def test_the_evaluator_reads_github_semantics(self):
        # null and '' compare equal, strings case-insensitively, startsWith too.
        self.assertTrue(evaluate("inputs.x == ''", {}))
        self.assertTrue(evaluate("inputs.x == null", {'inputs.x': ''}))
        self.assertTrue(evaluate("a == 'PUSH'", {'a': 'push'}))
        self.assertFalse(evaluate("a != 'push'", {'a': 'Push'}))
        self.assertTrue(evaluate("startsWith(r, 'refs/tags/v')", {'r': 'refs/tags/v1.2.3'}))
        self.assertFalse(evaluate("!(a == 'x') && true", {'a': 'x'}))
        self.assertTrue(evaluate("(a == 'x' && false) || b == 'y'", {'a': 'x', 'b': 'y'}))
        # VC-11: `!` binds tighter than `==` (GitHub's precedence table).
        self.assertFalse(evaluate("!a == b", {'a': 'x', 'b': 'y'}))
        self.assertTrue(evaluate("!a == false", {'a': 'x'}))
        self.assertTrue(evaluate("!(a == b)", {'a': 'x', 'b': 'y'}))
        self.assertTrue(evaluate("!fromJSON(s || 'false')", {}))
        self.assertFalse(evaluate("!fromJSON(s || 'false')", {'s': 'true'}))

    def test_apply_production_runs_only_for_a_release_tag_or_the_button(self):
        expr = _job_if(self.jobs['apply-production'])
        for label, context, expected, _ in _CASES:
            with self.subTest(label):
                self.assertIs(evaluate(expr, context), expected, label)

    def test_the_rollback_runs_only_from_the_button(self):
        expr = _job_if(self.jobs['rollback'])
        for label, context, _, expected in _CASES:
            with self.subTest(label):
                self.assertIs(evaluate(expr, context), expected, label)

    def test_a_push_disjunct_is_always_bound_to_a_release_tag(self):
        # Belt and braces for a future edit: wherever apply-production's `if`
        # accepts the event `push`, the same conjunction demands a v… tag.
        expr = _job_if(self.jobs['apply-production'])
        for part in expr.split('||'):
            if "'push'" in part:
                self.assertIn("startsWith(github.ref, 'refs/tags/v')", part)

    def test_the_runbook_says_w1_is_run_by_hand(self):
        doc = (_WF.parents[1] / 'docs' / 'deploy' / 'MERGE-CHECKLIST.md').read_text(encoding='utf-8')
        self.assertIn('Run workflow', doc)
        self.assertIn('supabase-migrate', doc)



# ── W6 is manual (launch item E6, owner decision 2026-11-15) ────────────────
#
# On a private repository under Free, Pro or Team the production environment
# approves nothing, so a W6 inside release.yml advertised every tag to every
# school PC and Pi before anyone had tried it. W6 now runs only when the owner
# starts it, after the tag's .exe and Pi tarball ran on real hardware.

_W6 = _WF / 'publish-gui-version.yml'
_UPDATE_VARS = ('GUI_RELEASE_REPO', 'GUI_DOWNLOAD_URL', 'GUI_INSTALLER_SHA256',
                'PI_AGENT_SHA256', 'GUI_VERSION')
_SET_RE = re.compile(r'railway variable set "([A-Z0-9_]+)=([^"]*)"((?:[^\n]*\\\n)*[^\n]*)')


def _steps(block: str) -> list:
    """(name, text) of each `- name:` step of one job block, in order."""
    body = block[block.index('\n    steps:\n'):]
    parts = re.split(r'(?m)^      - name: ', body)[1:]
    return [(p.split('\n', 1)[0].strip(), p) for p in parts]


_RAILWAY_CALL = re.compile(r'(^|[\s;&|(])railway\s+[a-z]', re.M)


def _code(text: str) -> str:
    """`text` without its comment lines."""
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))


def _railway_sets(text: str) -> list:
    """(variable, value, skips the deploy?) of every `railway variable set`."""
    return [(m.group(1), m.group(2), '--skip-deploys' in m.group(3)) for m in _SET_RE.finditer(text)]


def w6_problems(text: str) -> list:
    """Why publish-gui-version.yml would not be a manual, check-first W6."""
    problems = []
    triggers = re.findall(r'^  ([a-z_]+):', _on_block(text), re.M)
    if triggers != ['workflow_dispatch']:
        problems.append(f'triggers are {triggers!r}, not only workflow_dispatch')
    if not re.search(r'(?m)^      version:\n        description: .*\n        required: true\n', _on_block(text)):
        problems.append('no required `version` input')
    jobs = _jobs(text)
    if list(jobs) != ['publish-gui-version']:
        return problems + [f'jobs are {list(jobs)!r}, not exactly publish-gui-version']
    block = jobs['publish-gui-version']
    if 'cancel-in-progress: false' not in text:
        problems.append('a second dispatch could cancel one halfway through the variable sets')
    steps = _steps(block)
    names = [n for n, _ in steps]
    install = 'Install Railway CLI (pinned release binary, SHA-256 checked)'
    if install not in names:
        return problems + ['no pinned Railway CLI install step']
    first_change = names.index(install)
    checks = '\n'.join(s for _, s in steps[:first_change])
    for needle, why in (
        ('refs/heads/main', 'runs from main'),
        ('releases/tags/${TAG}', 'reads the release from the channel'),
        ('"private"', 'proves the channel public'),
        ('sha256:([0-9a-f]{64})', "reads GitHub's recorded digests"),
        ('EduBotics_Setup.exe', 'checks the installer'),
        ('edubotics-pi-agent.tar.gz', 'checks the Pi tarball'),
        ('"$tgz" pi_agent/VERSION ', "reads the tarball's version"),
        ('"$tgz" pi_agent/docker/versions.env ', "reads the tarball's IMAGE_TAG"),
        ('for repo in ', 'probes the -opi images'),
    ):
        if needle not in checks:
            problems.append(f'no check before the Railway CLI install: {why}')
    if _RAILWAY_CALL.search(_code(checks)):
        problems.append('a step before the Railway CLI install runs railway')
    downloads = _code(checks).split('DOWNLOAD_URL="https://github.com/', 1)[-1].split('sha256sum', 1)[0]
    if 'Authorization' in downloads or '-u ' in downloads:
        problems.append('the asset download sends a credential: the fleet downloads anonymously')
    sets = _railway_sets(block)
    if [v for v, _, _ in sets] != list(_UPDATE_VARS):
        problems.append(f'sets {[v for v, _, _ in sets]!r}, not {list(_UPDATE_VARS)!r} in that order')
    else:
        if [skip for _, _, skip in sets] != [True, True, True, True, False]:
            problems.append('every variable but GUI_VERSION (last, the one redeploy) must --skip-deploys')
    set_steps = [n for n, s in steps if 'railway variable set' in s]
    if len(set_steps) != 1 or names.index(set_steps[0]) <= first_change:
        problems.append('the variables must be set in one step after the CLI install')
    return problems


class W6IsManual(unittest.TestCase):
    def setUp(self):
        self.text = _W6.read_text(encoding='utf-8')

    def test_publish_gui_version_is_a_manual_check_first_w6(self):
        self.assertEqual(w6_problems(self.text), [])

    def test_the_check_has_teeth(self):
        mutations = {
            'a push trigger': self.text.replace('on:\n  workflow_dispatch:\n', 'on:\n  push:\n    tags: ["v*"]\n  workflow_dispatch:\n', 1),
            'a workflow_call trigger': self.text.replace('on:\n  workflow_dispatch:\n', 'on:\n  workflow_call:\n  workflow_dispatch:\n', 1),
            'GUI_VERSION before the hashes': self.text.replace(
                'railway variable set "GUI_INSTALLER_SHA256=', 'railway variable set "GUI_VERSION_X=', 1),
            'GUI_VERSION with --skip-deploys': self.text.replace(
                '"GUI_VERSION=${VERSION}" \\\n              --service scintillating-empathy --environment production >/dev/null',
                '"GUI_VERSION=${VERSION}" \\\n              --service scintillating-empathy --environment production --skip-deploys >/dev/null', 1),
            'no digest check': self.text.replace('sha256:([0-9a-f]{64})', 'sha256:(.*)', 1),
            'no tarball version check': self.text.replace('"$tgz" pi_agent/VERSION ', '"$tgz" pi_agent/README ', 1),
            'no tarball IMAGE_TAG check': self.text.replace('"$tgz" pi_agent/docker/versions.env ', '"$tgz" pi_agent/x ', 1),
            'a token on the download': self.text.replace('curl -fsSL --retry 3 --retry-connrefused --max-time 600 -o "$exe"',
                                                          'curl -fsSL -H "Authorization: Bearer ${GH_API_TOKEN}" --retry 3 --retry-connrefused --max-time 600 -o "$exe"', 1),
            'railway in a check step': self.text.replace('      - name: Gate the Pi update on the four -opi images\n',
                                                         '      - name: Early\n        run: railway whoami\n      - name: Gate the Pi update on the four -opi images\n', 1),
            'not tied to main': self.text.replace('refs/heads/main', 'refs/heads/', 1),
            'cancellable': self.text.replace('cancel-in-progress: false', 'cancel-in-progress: true', 1),
        }
        for label, text in mutations.items():
            with self.subTest(label):
                self.assertNotEqual(text, self.text, label)
                self.assertNotEqual(w6_problems(text), [], label)

    def test_no_other_workflow_sets_the_update_gate_or_starts_w6(self):
        for path in sorted(_WF.glob('*.yml')):
            if path.name == _W6.name:
                continue
            text = path.read_text(encoding='utf-8')
            with self.subTest(workflow=path.name):
                for var, _, _ in _railway_sets(text):
                    self.assertNotIn(var, _UPDATE_VARS, f'{path.name} sets {var}')
                # Only comments may name it: no `uses:`, no `gh workflow run`,
                # no dispatch through the API.
                self.assertNotIn('publish-gui-version.yml', _code(text), f'{path.name} starts W6')
                self.assertNotIn('workflow run publish-gui-version', _code(text))

    def test_release_yml_has_no_w6_job(self):
        jobs = _jobs((_WF / 'release.yml').read_text(encoding='utf-8'))
        self.assertNotIn('publish-gui-version', jobs)
        for name, block in jobs.items():
            with self.subTest(job=name):
                self.assertNotIn('uses: ./.github/workflows/publish-gui-version.yml', block)
        # The release ends in a job that changes nothing and says so.
        self.assertIn('next-step', jobs)
        self.assertIn('    permissions: {}\n', jobs['next-step'])
        self.assertNotIn('environment:', jobs['next-step'])
        self.assertNotIn('secrets.', jobs['next-step'])

    def test_the_runbooks_say_w6_is_run_by_hand(self):
        root = _WF.parents[1]
        for rel in ('docs/deploy/DEPLOY.md', 'docs/deploy/MERGE-CHECKLIST.md',
                    'docs/deploy/PRIVATE-REPOSITORY.md', 'CLAUDE.md'):
            with self.subTest(doc=rel):
                self.assertIn('publish-gui-version.yml', (root / rel).read_text(encoding='utf-8'))


# ── Nothing softens a production write (2026-11-15) ─────────────────────────
#
# A review of 2.38.0 mutated the workflows: each edit below left this file
# green while it made a production write skip, report success after failing,
# or act on another commit. `w2_after_w1_problems` and `softening_problems`
# hold them.

def w2_after_w1_problems(release_text: str) -> list:
    """Why release.yml's W2 (`cloud-api`) could run after a W1 that did not
    succeed, or after any other need that did not: a skipped W1 is the owner's
    `skip_supabase` lever (VD-04) and allowed, a failed or cancelled one never."""
    jobs = _jobs(release_text)
    block = jobs['cloud-api']
    needs = _needs(block)
    if 'supabase' not in needs:
        return ['W2 does not wait for W1 (`supabase` is not in its needs)']
    known = _declared_inputs(release_text)
    expr = _job_if(block, default=None)
    problems = []

    def runs(results):
        ctx = {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.99.0',
               '__success__': all(r == 'success' for r in results.values())}
        ctx.update({f'needs.{n}.result': r for n, r in results.items()})
        return _if_runs(expr, ctx, known)

    good = {n: 'success' for n in needs}
    for result, expected in (('success', True), ('skipped', True), ('failure', False), ('cancelled', False)):
        try:
            got = runs({**good, 'supabase': result})
        except ValueError as exc:
            return [f"W2's if: cannot be evaluated: {exc}"]
        if got is not expected:
            problems.append(f'W2 {"runs" if got else "is skipped"} after a W1 that ended {result}')
    for need in needs:
        if need == 'supabase':
            continue
        for result in ('failure', 'cancelled', 'skipped'):
            if runs({**good, need: result}):
                problems.append(f'W2 runs after `{need}` ended {result}')
    return problems


_PRODUCTION_FILES = ('supabase-migrate.yml', 'railway-deploy-cloud-api.yml',
                     'railway-deploy-teacher-web.yml', 'publish-gui-version.yml', 'release.yml')
# The W1 jobs whose steps may carry no `if:` at all.
_W1_PLAIN_JOBS = ('validate', 'apply-production', 'rollback', 'refuse-unsupported-target')
_WRITES = re.compile(r'supabase db push|\bpsql\b|\brailway (?:up|variable set)\b|railway-deploy\.sh')


def _all_steps(block: str) -> list:
    """The text of every step (`- name:` or `- uses:`) of one job block."""
    if '\n    steps:\n' not in block:
        return []
    return re.split(r'(?m)^      - ', block[block.index('\n    steps:\n'):])[1:]


def softening_problems(texts: dict) -> list:
    """Why a production write could quietly not happen, report success after
    failing, or act on another commit, in the workflows that write production."""
    problems = []
    for fname in _PRODUCTION_FILES:
        text = texts[fname]
        if re.search(r'(?m)^\s*continue-on-error:', _code(text)):
            problems.append(f'{fname}: continue-on-error lets a failed production write report success')
        for job, block in _jobs(text).items():
            gated = (fname, job) in GATED
            for step in _all_steps(block):
                code = _code(step)
                if 'actions/checkout@' in code and re.search(r'(?m)^          ref:', code):
                    problems.append(f"{fname}::{job} checks out another ref than the run's own commit")
                if re.search(r'(?m)^        if:', code):
                    if fname == 'supabase-migrate.yml' and job in _W1_PLAIN_JOBS:
                        problems.append(f'{fname}::{job} has a step-level if: (a step that can be skipped)')
                    elif gated and _WRITES.search(code):
                        problems.append(f'{fname}::{job}: the step that writes production has an if:')
    for fname in _PRODUCTION_FILES[:4]:
        m = re.search(r'(?m)^concurrency:\n((?:(?:  .*|\s*#.*)\n)+)', texts[fname])
        if not m or not re.search(r'(?m)^  cancel-in-progress: false\s*$', m.group(1)):
            problems.append(f'{fname}: a newer run could cancel a production write halfway')
    if not re.search(r'(?m)^  group: supabase-migrate-production\s*$', texts['supabase-migrate.yml']):
        problems.append('supabase-migrate.yml: W1 lost its one project-scoped group')
    return problems


class NothingSoftensAProductionWrite(unittest.TestCase):
    def setUp(self):
        self.texts = {name: (_WF / name).read_text(encoding='utf-8') for name in _PRODUCTION_FILES}

    def test_w2_never_follows_a_w1_that_did_not_succeed(self):
        self.assertEqual(w2_after_w1_problems(self.texts['release.yml']), [])

    def test_no_production_write_is_softened(self):
        self.assertEqual(softening_problems(self.texts), [])

    def test_the_checks_have_teeth(self):
        """Every edit the 2026-11-15 review found unflagged (VD-03 among them)."""
        def edit(name, old, new):
            texts = dict(self.texts)
            texts[name] = texts[name].replace(old, new, 1)
            self.assertNotEqual(texts[name], self.texts[name], (name, old))
            return texts

        def first_checkout(name, job):
            text = self.texts[name]
            i = text.index(f'\n  {job}:\n')
            j = text.index('persist-credentials: false\n', i) + len('persist-credentials: false\n')
            texts = dict(self.texts)
            texts[name] = text[:j] + '          ref: refs/heads/main\n' + text[j:]
            return texts

        release = self.texts['release.yml']
        release_mutations = {
            'W2 tolerates a failed W1': release.replace(
                "needs.supabase.result == 'skipped')",
                "needs.supabase.result == 'skipped' || needs.supabase.result == 'failure')", 1),
            'W2 ignores the trainer image': release.replace(
                "      && needs.trainer-image.result == 'success'\n", '', 1),
        }
        for label, text in release_mutations.items():
            with self.subTest(label):
                self.assertNotEqual(text, release, label)
                self.assertNotEqual(w2_after_w1_problems(text), [], label)

        migrate = 'supabase-migrate.yml'
        softenings = {
            'continue-on-error on the refuse step': edit(
                migrate, '      - name: Refuse\n', '      - name: Refuse\n        continue-on-error: true\n'),
            'continue-on-error on apply-production': edit(
                migrate, '    needs: [validate]\n    # SA-13', '    needs: [validate]\n    continue-on-error: true\n    # SA-13'),
            'a step-level if on the push step': edit(
                migrate, '      - name: Apply pending migrations\n',
                "      - name: Apply pending migrations\n        if: github.event_name == 'workflow_dispatch'\n"),
            'apply-production checks out another ref': first_checkout(migrate, 'apply-production'),
            'W1 cancels in progress': edit(
                migrate, '  group: supabase-migrate-production\n  cancel-in-progress: false\n',
                '  group: supabase-migrate-production\n  cancel-in-progress: true\n'),
            'W1 loses its project-scoped group': edit(
                migrate, '  group: supabase-migrate-production\n', '  group: supabase-migrate-${{ github.ref }}\n'),
            'continue-on-error on the W2 deploy job': edit(
                'railway-deploy-cloud-api.yml', '    needs: [schema-probe]\n',
                '    needs: [schema-probe]\n    continue-on-error: true\n'),
            'a step-level if on the W2 deploy step': edit(
                'railway-deploy-cloud-api.yml', '      - name: Deploy\n',
                "      - name: Deploy\n        if: github.event_name == 'workflow_dispatch'\n"),
            'W3 deploy checks out another ref': first_checkout('railway-deploy-teacher-web.yml', 'deploy'),
            'W2 cancels in progress': edit(
                'railway-deploy-cloud-api.yml', '  cancel-in-progress: false\n', '  cancel-in-progress: true\n'),
            'continue-on-error in the release': edit(
                'release.yml', '    uses: ./.github/workflows/supabase-migrate.yml\n',
                '    uses: ./.github/workflows/supabase-migrate.yml\n    continue-on-error: true\n'),
        }
        for label, texts in softenings.items():
            with self.subTest(label):
                self.assertNotEqual(softening_problems(texts), [], label)

    def test_the_evaluator_refuses_a_name_it_cannot_know(self):
        with self.assertRaises(ValueError):
            evaluate("needs.x.outputs.y == ''", {}, known=set())
        self.assertTrue(evaluate("inputs.declared == ''", {}, known={'inputs.declared'}))
        self.assertTrue(evaluate('always()', {'__success__': False}))
        self.assertFalse(evaluate('success()', {'__success__': False}))
        self.assertTrue(evaluate('failure()', {'__success__': False}))


if __name__ == '__main__':
    unittest.main()
