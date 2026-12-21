# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""SA-13 (2026-11-13): every job that changes production waits for a person.

The six jobs that write production (the migration apply and rollback, the two
Railway deploys, the trainer-image variable and W6's update gate) name
``environment: production``; the environment's required reviewers are the
gate (owner setting, docs/deploy/DEPLOY.md section 0). Each job block must
carry exactly that line, and no other job carries an environment, so the
gated set cannot drift silently either way.

That gate exists only on a public repository or with GitHub Enterprise: on a
private repository under Free, Pro or Team an environment has no required
reviewers (verification round B, VB-02). So, by owner decision (2026-11-15),
the migrations (W1) never run on a push: `MigrationsAreManual` holds
supabase-migrate.yml free of a push trigger and evaluates the gated `if:`
expressions (a small evaluator of GitHub's expression subset, strict: a name
the scenario does not state is an error, never null) for a push to main, a
release tag, a dispatched release and the „Run workflow" button.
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

Review of 2026-11-15 (and VD-03): `ProductionJobsCannotBeSkippedSilently`
simulates each production workflow's job graph for every way a production
run arrives and fails when a production job or one of its steps would be
skipped, when a deploy still runs after a job it needs failed, on any
`continue-on-error` where a failure is the signal, on a checkout of or a git
switch to another ref inside a production job, and on `cancel-in-progress`
for a workflow that writes production (release.yml's newer-tag-wins rule is
the one exception). Its negative controls are the review's mutations.

Phase 0 (spec A WP-A8, D-A12): release.yml has two modes, decided from git
ancestry by version-preflight. A tag on main is a normal release (every job
as before); a tag on a release/* branch is a maintenance release, which skips
every job that writes the database, the cloud API, the trainer image variable
or the teacher web, and still builds the images, the installer and the Pi
tarball. The job-graph simulation proves both modes, `ReleaseModeIsDecidedByAncestry`
runs the mode step against a real git history, and `CiRunsOnReleaseBranches`
holds ci.yml to main and release/**.

Spec C, C4-00 (owner decisions Q-C1, Q-C13 = b): `main` stops building the WSL
product. A tag on main is a CLOUD-ONLY release: W1, W2a, W2b, W2 and W3 run as
before and no client is built (W4, W5, W5b and next-step are skipped; the
summary job `next-step-cloud` says so). version-preflight decides it in its
step `product` from the committed marker `.github/release-mode`; a maintenance
release still builds every client. `ReleaseProductIsDecidedByTheMarker` runs
that step under bash, and the simulation proves every arrival, an empty
product output included: the client jobs need `client_build == 'true'`.

Owner decision D10 (review CI-13): the steps of every job a production job
needs are checked too, not only the gated jobs' own, and the one step a
release may skip, version-preflight's release-channel check, is an explicit
exception per arrival in `STEP_SKIPS` (a cloud-only release uploads nothing;
a dispatch is no tag push); an unlisted skip or a stale exception fails. And
docker-publish.yml (W4) refuses a hand dispatch on main while release.yml's
call on a maintenance tag still builds: `DockerPublishRefusesADispatchOnMain`
simulates its job graph with the caller's event and ref.
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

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

# The job-status functions; they read the `status` an evaluation is given.
STATUS_FUNCTIONS = ('success', 'failure', 'always', 'cancelled')
ALL_SUCCEEDED = {'success': True, 'failure': False, 'always': True, 'cancelled': False}


class UnknownName(ValueError):
    """A context name the scenario does not define (review of 2026-11-15:
    reading it as null let `needs.x.outputs.y == ''` pass as „runs")."""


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


def _parse(expr: str):
    """The expression as a tree, with GitHub's precedence, tightest first:
    ( ), !, == and !=, &&, || (VC-11: `!` binds to its operand)."""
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
            node = or_()
            take('op', ')')
            return node
        if kind == 'str':
            take()
            return ('lit', value)
        if kind == 'name':
            take()
            if value == 'null':
                return ('lit', None)
            if value in ('true', 'false'):
                return ('lit', value == 'true')
            if peek() == ('op', '('):
                take()
                args = []
                if peek() != ('op', ')'):
                    args.append(or_())
                    while peek() == ('op', ','):
                        take()
                        args.append(or_())
                take('op', ')')
                return ('call', value, args)
            return ('name', value)
        raise ValueError(f'unexpected token {peek()}')

    def unary():
        if peek() == ('op', '!'):
            take()
            return ('not', unary())
        return primary()

    def comparison():
        left = unary()
        if peek() in (('op', '=='), ('op', '!=')):
            op = take()[1]
            return ('eq' if op == '==' else 'ne', left, unary())
        return left

    def and_():
        node = comparison()
        while peek() == ('op', '&&'):
            take()
            node = ('and', node, comparison())
        return node

    def or_():
        node = and_()
        while peek() == ('op', '||'):
            take()
            node = ('or', node, and_())
        return node

    tree = or_()
    if pos[0] != len(toks):
        raise ValueError(f'trailing tokens {toks[pos[0]:]}')
    return tree


def _eval(node, context: dict, status):
    kind = node[0]
    if kind == 'lit':
        return node[1]
    if kind == 'name':
        if node[1] not in context:
            raise UnknownName(node[1])
        return context[node[1]]
    if kind == 'not':
        return not _truthy(_eval(node[1], context, status))
    if kind in ('eq', 'ne'):
        same = _loose_eq(_eval(node[1], context, status), _eval(node[2], context, status))
        return same if kind == 'eq' else not same
    if kind == 'and':  # GitHub's && and || short-circuit and return an operand
        left = _eval(node[1], context, status)
        return _eval(node[2], context, status) if _truthy(left) else left
    if kind == 'or':
        left = _eval(node[1], context, status)
        return left if _truthy(left) else _eval(node[2], context, status)
    name, args = node[1], node[2]
    if name in STATUS_FUNCTIONS:
        if status is None or args:
            raise ValueError(f'{name}() outside a job or step if')
        return status[name]
    values = [_eval(a, context, status) for a in args]
    if name == 'startsWith':
        hay, needle = (str(a if a is not None else '') for a in values)
        return hay.lower().startswith(needle.lower())
    if name == 'contains':
        hay, needle = values
        if isinstance(hay, list):
            return any(_loose_eq(item, needle) for item in hay)
        return str(needle if needle is not None else '').lower() in str(hay if hay is not None else '').lower()
    if name == 'fromJSON':
        arg = values[0]
        return json.loads(arg if isinstance(arg, str) else json.dumps(arg))
    raise ValueError(f'unknown function {name}')


def uses_status_function(expr: str) -> bool:
    toks = _tokens(expr)
    return any(tok == ('name', fn) and i + 1 < len(toks) and toks[i + 1] == ('op', '(')
               for i, tok in enumerate(toks) for fn in STATUS_FUNCTIONS)


def evaluate(expr: str, context: dict, status: dict | None = None):
    """A small evaluator for the subset of GitHub's expression language the
    gated `if:` lines use: `||`, `&&` (both short-circuit), `!`, `==`, `!=`,
    parentheses, string literals, `null`/`true`/`false`, `startsWith`,
    `contains`, `fromJSON`, the status functions (from `status`) and dotted
    context names. A name the context does not define raises `UnknownName`:
    the scenario must state every value an expression can read, null
    included, instead of the model guessing null (review of 2026-11-15)."""
    return _truthy(_eval(_parse(expr), context, status))


def _job_if(block: str) -> str:
    """The `if:` of one job block, folded or plain, without `${{ }}`."""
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


def _load(text: str) -> dict:
    return yaml.safe_load(text)


def _triggers(doc: dict) -> dict:
    # PyYAML reads the bare key `on` as the boolean True.
    return doc.get(True) or doc.get('on') or {}


def _declared_input_names(text: str) -> set:
    names = set()
    for trigger in _triggers(_load(text)).values():
        if isinstance(trigger, dict):
            names |= set((trigger.get('inputs') or {}).keys())
    return names


def inputs_context(text: str, given: dict | None = None) -> dict:
    """`inputs.<name>` for EVERY input the workflow declares: the given
    value, else null (GitHub's value for an input this arrival does not
    carry). Strict on purpose: a name outside the declaration is an error."""
    declared = _declared_input_names(text)
    unknown = sorted(set(given or {}) - declared)
    if unknown:
        raise ValueError(f'inputs the workflow does not declare: {unknown}')
    ctx = {f'inputs.{name}': None for name in declared}
    ctx.update({f'inputs.{k}': v for k, v in (given or {}).items()})
    return ctx


# How a release arrives in release.yml: the caller's github values and
# release.yml's own inputs (skip_supabase at its default on a dispatch).
# Since C4-00 every release from main is cloud-only: version-preflight answers
# maintenance=false and client_build=false.
RELEASE_ARRIVALS = {
    'a cloud-only tag on main': ({'github.event_name': 'push', 'github.ref': 'refs/tags/v3.0.1',
                                  'needs.version-preflight.outputs.maintenance': 'false',
                                  'needs.version-preflight.outputs.client_build': 'false'}, {}),
    'a dispatched cloud-only release': ({'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
                                         'needs.version-preflight.outputs.maintenance': 'false',
                                         'needs.version-preflight.outputs.client_build': 'false'},
                                        {'reason': 'x', 'skip_supabase': False}),
}
# A tag on a release/* branch (Phase 0, WP-A8): version-preflight decides
# maintenance=true from git ancestry, and nothing in production may change.
MAINTENANCE_ARRIVAL = {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.41.5',
                       'needs.version-preflight.outputs.maintenance': 'true',
                       'needs.version-preflight.outputs.client_build': 'true'}
# What a maintenance release runs, and what it must skip.
MAINTENANCE_RUNS = {'version-preflight', 'docker', 'installer', 'pi-agent-tarball', 'next-step'}
MAINTENANCE_SKIPS = {'supabase', 'trainer-image', 'trainer-image-var', 'cloud-api', 'teacher-web',
                     'next-step-cloud'}
# What a cloud-only release from main runs, and what it must skip (C4-00).
CLOUD_JOBS = {'supabase', 'trainer-image', 'trainer-image-var', 'cloud-api', 'teacher-web'}
CLOUD_ONLY_RUNS = {'version-preflight', *CLOUD_JOBS, 'next-step-cloud'}
CLOUD_ONLY_SKIPS = {'docker', 'installer', 'pi-agent-tarball', 'next-step'}
# The skipped jobs whose OWN `if:` must refuse a maintenance release, not only
# a skipped need (teacher-web needs cloud-api to have succeeded).
MAINTENANCE_SELF_GATED = ('supabase', 'trainer-image', 'trainer-image-var', 'cloud-api')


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
    apply_if = _job_if(migrate_jobs['apply-production'])
    refuse_if = _job_if(migrate_jobs['refuse-unsupported-target'])
    release_if = _job_if(block)
    for label, (github, own_inputs) in RELEASE_ARRIVALS.items():
        try:
            # Each `if:` read with every job it needs succeeded (the job graph
            # itself is ProductionJobsCannotBeSkippedSilently's).
            if not evaluate(release_if, {**github, **inputs_context(release_text, own_inputs)}, ALL_SUCCEEDED):
                problems.append(f'{label}: release.yml skips its `supabase` job')
            # Inside the call, `inputs` are the callee's: its workflow_call
            # defaults merged with what release.yml passes, null otherwise.
            callee = {**github, **inputs_context(migrate_text, inputs)}
            if not evaluate(apply_if, callee, ALL_SUCCEEDED):
                problems.append(f'{label}: apply-production would be skipped')
            if evaluate(refuse_if, callee, ALL_SUCCEEDED):
                problems.append(f'{label}: the call would be refused')
        except (UnknownName, ValueError) as exc:
            problems.append(f'{label}: cannot evaluate ({type(exc).__name__}: {exc})')
    try:
        if evaluate(release_if, {**MAINTENANCE_ARRIVAL, **inputs_context(release_text, {})}, ALL_SUCCEEDED):
            problems.append('a maintenance tag: release.yml would run its `supabase` job')
    except (UnknownName, ValueError) as exc:
        problems.append(f'a maintenance tag: cannot evaluate ({type(exc).__name__}: {exc})')
    return problems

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

    def test_an_explicit_target_production_is_accepted(self):
        # VD-03: a release that names the target it means passes.
        release = _with_block((_WF / 'release.yml').read_text(encoding='utf-8'), '      target: production\n')
        self.assertEqual(release_call_problems(release, self.text), [])
        self.assertEqual(workflow_problems({'release.yml': release}), [])

    def test_the_check_has_teeth(self):
        """Negative controls: each mutation that would make a release skip
        its production apply is caught, with and without an explicit
        `target: production` already in the call (VD-03: the controls used to
        add a second `with:` block, which an explicit target defeated)."""
        plain = (_WF / 'release.yml').read_text(encoding='utf-8')
        uses = '    uses: ./.github/workflows/supabase-migrate.yml\n'
        for base_label, release in (('as shipped', plain),
                                    ('with target: production', _with_block(plain, '      target: production\n'))):
            mutations = {
                'passes target branch': _with_block(release, '      target: branch\n'),
                'passes target as an expression': _with_block(release, '      target: ${{ inputs.where }}\n'),
                'passes an input the callee does not know': _with_block(
                    release, '      target: production\n      skip: true\n'),
                'stops calling it': release.replace(uses, uses.replace('supabase-migrate', 'trainer-image')),
                'skips the job on a tag': release.replace(
                    "github.event_name != 'workflow_dispatch' ||", "github.event_name == 'never' &&", 1),
            }
            for label, text in mutations.items():
                with self.subTest(base=base_label, mutation=label):
                    self.assertNotEqual(text, release, label)
                    self.assertNotEqual(release_call_problems(text, self.text), [], label)
        # ...and on the callee's side: a default other than production, for a
        # release that names no target, whatever the shipped call passes
        # (one that names production is immune).
        callee = self.text.replace('        default: "production"\n        type: string',
                                   '        default: "branch"\n        type: string', 1)
        self.assertNotEqual(callee, self.text)
        self.assertNotEqual(release_call_problems(_with_block(plain, None), callee), [])
        self.assertEqual(release_call_problems(_with_block(plain, '      target: production\n'), callee), [])

    def test_any_other_target_fails_the_run_loudly(self):
        expr = _job_if(self.jobs['refuse-unsupported-target'])
        self.assertIn('exit 1', self.jobs['refuse-unsupported-target'])
        for label, context, apply_expected, rollback_expected in _CASES:
            target = context.get('inputs.target')
            loud = context['github.event_name'] != 'pull_request' and target != 'production'
            with self.subTest(label):
                self.assertIs(evaluate(expr, self._ctx(context)), loud, label)
                if loud:
                    self.assertFalse(apply_expected or rollback_expected, label)

    def _ctx(self, case: dict) -> dict:
        """A _CASES context with every declared input stated (null unless given)."""
        github = {k: v for k, v in case.items() if not k.startswith('inputs.')}
        given = {k[len('inputs.'):]: v for k, v in case.items() if k.startswith('inputs.')}
        return {**github, **inputs_context(self.text, given)}

    def test_the_evaluator_reads_github_semantics(self):
        # null and '' compare equal, strings case-insensitively, startsWith too.
        self.assertTrue(evaluate("inputs.x == ''", {'inputs.x': None}))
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
        self.assertTrue(evaluate("!fromJSON(s || 'false')", {'s': None}))
        self.assertFalse(evaluate("!fromJSON(s || 'false')", {'s': 'true'}))
        self.assertFalse(evaluate("!fromJSON(s || 'false')", {'s': True}))
        # Review of 2026-11-15: an unknown name is an error, never null…
        with self.assertRaises(UnknownName):
            evaluate("needs.version-preflight.outputs.version == ''", {})
        # …but a short-circuited operand is never read, as on GitHub.
        self.assertTrue(evaluate("a == 'x' || nobody.knows", {'a': 'x'}))
        self.assertFalse(evaluate("a == 'y' && nobody.knows", {'a': 'x'}))
        # The status functions read the given job status.
        self.assertTrue(evaluate("always() && a == 'x'", {'a': 'x'}, {'always': True}))
        self.assertFalse(evaluate("success()", {}, {'success': False}))
        with self.assertRaises(ValueError):
            evaluate("success()", {})
        self.assertTrue(uses_status_function("always() && x"))
        self.assertFalse(uses_status_function("github.event_name == 'always'"))

    def test_apply_production_runs_only_for_a_release_tag_or_the_button(self):
        expr = _job_if(self.jobs['apply-production'])
        for label, context, expected, _ in _CASES:
            with self.subTest(label):
                self.assertIs(evaluate(expr, self._ctx(context)), expected, label)

    def test_the_rollback_runs_only_from_the_button(self):
        expr = _job_if(self.jobs['rollback'])
        for label, context, _, expected in _CASES:
            with self.subTest(label):
                self.assertIs(evaluate(expr, self._ctx(context)), expected, label)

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




# ── Production jobs cannot be skipped, softened or redirected in silence ────
#
# Review of 2026-11-15 (and VD-03, verification round D): judging each `if:`
# alone missed edits that skip or soften a production write through the job
# graph. A simulation of each production workflow's job graph, with GitHub's
# rules (a job without a status function in its `if:` runs only when every
# `needs` succeeded; a skipped need skips it), now judges, for every way a
# production run arrives: every production job and every one of its steps
# runs; a failed upstream job skips it (a deploy never tolerates a failed
# migration); no `continue-on-error` turns a failure into success; no step
# checks out or switches to another ref; and no newer run cancels one halfway.

_FILES = ('supabase-migrate.yml', 'release.yml', 'railway-deploy-cloud-api.yml',
          'railway-deploy-teacher-web.yml', 'publish-gui-version.yml', 'release-installer.yml',
          'installer-build.yml')
# Jobs of release.yml that change production through the workflow they call.
_RELEASE_CALLERS = ('supabase', 'cloud-api', 'teacher-web', 'docker', 'installer', 'pi-agent-tarball')
# W5 (P19b, owner decision 2026-12-15): `publish` writes the GitHub Release every PC and Pi
# updates from, `build` calls the read-only build whose two jobs make what it attaches. On a tag
# each runs, every step of it runs, none runs after a job it needs failed, none may fail green.
_W5_JOBS = {('release-installer.yml', 'build'), ('release-installer.yml', 'publish'),
            ('installer-build.yml', 'build-rootfs'), ('installer-build.yml', 'build-installer')}
# Jobs of release.yml that SAY what was released: they must not run after any
# job they report on failed (verification round R1, CI-10: next-step-cloud
# without its W3 condition said „released" after a failed W2 or W3).
_RELEASE_REPORTERS = ('next-step-cloud',)
# release.yml's own `cancel-in-progress: true` is deliberate (a newer tag
# wins; each surface keeps its own serialised group): the one exception.
_CANCEL_EXEMPT = {'release.yml'}
# The steps of a job that reaches production (a gated job, a release caller or
# reporter, or any job one of them needs) that an arrival may skip:
# (file, job, step name) -> {arrival label: why}. Every other such step runs
# whenever everything succeeds, and an entry that matches no skip any more
# fails as stale (owner decision D10b, review CI-13).
_CHANNEL_STEP = 'Assert the public release channel is usable (tag pushes only)'
STEP_SKIPS = {
    ('release.yml', 'version-preflight', _CHANNEL_STEP): {
        'a cloud-only tag on main': 'owner decision D10b (CI-13): a cloud-only release uploads nothing to the '
                                    'release channel, so its usability is not a precondition',
        'a dispatched cloud-only release': 'a dispatch is no tag push (the step says „tag pushes only"), and a '
                                           'cloud-only release uploads nothing either',
        'a main tag whose product output is empty': 'nothing is uploaded without exactly client_build=true',
    },
}
_CHECKOUT_REFUSED_KEYS = ('ref', 'repository', 'token', 'ssh-key')
# Commands that change the checked-out tree. Reading history (`git fetch`,
# `git merge-base --is-ancestor`, `git rev-parse`, `git log`) stays allowed.
_GIT_REF_SWITCH = re.compile(
    r'\bgit\s+(?:-C\s+\S+\s+)?(?:checkout|switch|reset|restore|pull|rebase|worktree|cherry-pick|stash|merge)(?![\w-])')
_SUPABASE_USES = '    uses: ./.github/workflows/supabase-migrate.yml\n'


def _with_block(release_text: str, body: str | None) -> str:
    """release.yml with the `supabase` call's `with:` block replaced by
    `body`, or removed when `body` is None (a call that relies on the
    callee's workflow_call defaults)."""
    i = release_text.index(_SUPABASE_USES) + len(_SUPABASE_USES)
    rest = release_text[i:]
    m = re.match(r'    with:\n(?:      .*\n)+', rest)
    if m:
        rest = rest[m.end():]
    return release_text[:i] + ('' if body is None else '    with:\n' + body) + rest


def _as_list(value) -> list:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def _expr(value):
    """A job's or step's `if:` as an expression string, or None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return 'true' if value else 'false'
    text = str(value).strip()
    if text.startswith('${{') and text.endswith('}}'):
        text = text[3:-2]
    return text


def _runs(expr, context: dict, needs_results: dict, ancestor_results: dict | None = None) -> bool:
    """Does a job with `if: expr` run? `needs_results` are its DIRECT needs (the
    only ones the `needs` context holds); the status functions read every
    ANCESTOR (verification round R1, CI-11; GitHub: „If you have a chain of
    dependent jobs, failure() returns true if any ancestor job fails"): success()
    is every ancestor succeeded, so a SKIPPED ancestor makes it false too (as
    GitHub users report, actions/runner#2205: a job whose direct need ran by its
    own condition after its need was skipped is still skipped; review CI-13),
    failure() any ancestor failed. `ancestor_results` defaults to the direct
    needs."""
    ancestors = needs_results if ancestor_results is None else ancestor_results
    failed = any(r == 'failure' for r in ancestors.values())
    status = {'success': all(r == 'success' for r in [*needs_results.values(), *ancestors.values()]),
              'failure': failed, 'always': True, 'cancelled': False}
    if expr is None:
        return status['success']
    if not uses_status_function(expr) and not status['success']:
        return False  # GitHub's implicit `success() && (…)`
    ctx = dict(context)
    ctx.update({f'needs.{n}.result': r for n, r in needs_results.items()})
    return evaluate(expr, ctx, status)


def simulate(doc: dict, context: dict, fail=()) -> dict:
    """Each job's result for one arrival: 'success' when it runs (or
    'failure' when named in `fail`), 'skipped' when it does not."""
    jobs = doc['jobs']
    results = {}

    def result(name, seen=()):
        if name not in results:
            if name in seen:
                raise ValueError(f'a needs cycle at {name}')
            needs = {n: result(n, seen + (name,)) for n in _as_list(jobs[name].get('needs'))}
            ancestors = {u: result(u, seen + (name,)) for u in _upstream(jobs, name)}
            ran = _runs(_expr(jobs[name].get('if')), context, needs, ancestors)
            results[name] = ('failure' if name in fail else 'success') if ran else 'skipped'
        return results[name]

    for name in jobs:
        result(name)
    return results


def _upstream(jobs: dict, name: str) -> set:
    out, todo = set(), _as_list(jobs[name].get('needs'))
    while todo:
        need = todo.pop()
        if need not in out:
            out.add(need)
            todo.extend(_as_list(jobs[need].get('needs')))
    return out


def _call_inputs(release_text: str, migrate_text: str) -> dict:
    """What supabase-migrate.yml's `inputs` hold when release.yml calls it."""
    inputs = dict(_call_input_defaults(migrate_text))
    for line in (re.search(r'(?m)^    with:\n((?:      .*\n)+)', _jobs(release_text)['supabase']) or [None, ''])[1].splitlines():
        kv = re.match(r'^      ([A-Za-z0-9_-]+):\s*(.*?)\s*$', line)
        if kv:
            inputs[kv.group(1)] = kv.group(2).strip('"').strip("'")
    return inputs


def _arrivals(texts: dict) -> dict:
    """file → [(label, context, jobs that must run, jobs that must be skipped)]:
    every way a production run of that workflow arrives, with every value its
    expressions may read."""
    tag = {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.99.0'}
    button = {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main'}
    merge = {'github.event_name': 'push', 'github.ref': 'refs/heads/main'}
    mig, rel = texts['supabase-migrate.yml'], texts['release.yml']
    call = {k: v for k, v in _call_inputs(rel, mig).items() if k in _declared_input_names(mig)}
    out = {
        'supabase-migrate.yml': [
            ('a release tag', {**tag, **inputs_context(mig, call)}, {'apply-production'}, set()),
            ('a dispatched release', {**button, **inputs_context(mig, call)}, {'apply-production'}, set()),
            ('the button', {**button, **inputs_context(mig, {'target': 'production', 'rollback_to': '',
                                                              'reason': 'x'})}, {'apply-production'}, set()),
            ('the button, a rollback', {**button, **inputs_context(mig, {
                'target': 'production', 'reason': 'x',
                'rollback_to': '20261113140000_059_hf_reserved_namespaces_rollback'})}, {'rollback'}, set()),
        ],
        'release.yml': [
            *[(label, {**github, **inputs_context(rel, own)}, set(CLOUD_ONLY_RUNS), set(CLOUD_ONLY_SKIPS))
              for label, (github, own) in RELEASE_ARRIVALS.items()],
            ('a maintenance tag', {**MAINTENANCE_ARRIVAL, **inputs_context(rel, {})},
             set(MAINTENANCE_RUNS), set(MAINTENANCE_SKIPS)),
            # The job graph itself is closed where the preflight's own failure
            # is not modelled: an empty product output builds no client.
            ('a main tag whose product output is empty',
             {'github.event_name': 'push', 'github.ref': 'refs/tags/v3.0.1',
              'needs.version-preflight.outputs.maintenance': 'false',
              'needs.version-preflight.outputs.client_build': '', **inputs_context(rel, {})},
             {'version-preflight', *CLOUD_JOBS}, set(CLOUD_ONLY_SKIPS) | {'next-step-cloud'}),
        ],
        'publish-gui-version.yml': [
            ('the button', {**button, **inputs_context(texts['publish-gui-version.yml'], {
                'version': '2.99.0', 'installer_sha256': '', 'pi_agent_sha256': ''})},
             {'publish-gui-version'}, set()),
        ],
    }
    # W5 publishes on a tag: release.yml's call on a maintenance tag, or a hand dispatch run on a tag.
    # Inside a call `github.*` is the caller's; the build gets release-installer.yml's inputs (no
    # runner, no upload switch: their defaults).
    w5, build = texts['release-installer.yml'], texts['installer-build.yml']
    maintenance_tag = {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.41.5'}
    dispatched_on_a_tag = {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/tags/v2.41.5'}
    out['release-installer.yml'] = [
        ('a maintenance tag (release.yml calls it)', {**maintenance_tag, **inputs_context(w5, {'version_tag': ''})},
         {'build', 'publish'}, set()),
        ('a dispatch run on a tag', {**dispatched_on_a_tag, **inputs_context(w5, {'version_tag': 'v2.41.5'})},
         {'build', 'publish'}, set()),
    ]
    out['installer-build.yml'] = [
        (label, {**github, **inputs_context(build, {'version_tag': tag, 'runner-linux': '', 'runner-windows': '',
                                                    'skip-upload': False})},
         {'build-rootfs', 'build-installer'}, set())
        for label, github, tag in (('a maintenance tag (release-installer.yml calls it)', maintenance_tag, ''),
                                   ('a dispatch run on a tag', dispatched_on_a_tag, 'v2.41.5'))
    ]
    for name in ('railway-deploy-cloud-api.yml', 'railway-deploy-teacher-web.yml'):
        text = texts[name]
        out[name] = [
            ('a merge to main', {**merge, **inputs_context(text, {})}, {'deploy'}, set()),
            ('a release tag (release.yml calls it)', {**tag, **inputs_context(text, {})}, {'deploy'}, set()),
            ('the button', {**button, **inputs_context(text, {'reason': 'x'})}, {'deploy'}, set()),
        ]
    return out


_STEP_OUTPUT_RE = re.compile(r'\$\{\{\s*steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)\s*\}\}')


def _step_outputs(job_id: str, job: dict, context: dict) -> dict:
    """`steps.<id>.outputs.<name>` inside a job, read back from the arrival's
    `needs.<job>.outputs.<output>` through the job's own `outputs:` mapping."""
    out = {}
    for name, value in (job.get('outputs') or {}).items():
        m = _STEP_OUTPUT_RE.fullmatch(str(value).strip())
        key = f'needs.{job_id}.outputs.{name}'
        if m and key in context:
            out[f'steps.{m.group(1)}.outputs.{m.group(2)}'] = context[key]
    return out


def _step_problems(where: str, job: dict, context: dict, may_skip=lambda name: False) -> list:
    problems = []
    success = ALL_SUCCEEDED
    context = {**context, **_step_outputs(where, job, context)}
    for i, step in enumerate(job.get('steps') or []):
        label = f"{where} step {i + 1} ({step.get('name') or step.get('uses')})"
        expr = _expr(step.get('if'))
        if expr is not None and not evaluate(expr, context, success) and not may_skip(step.get('name')):
            problems.append(f'{label} is skipped when everything succeeds')
        if str(step.get('uses', '')).startswith('actions/checkout@'):
            refused = sorted(set(step.get('with') or {}) & set(_CHECKOUT_REFUSED_KEYS))
            if refused:
                problems.append(f"{label} checks out with {refused}: only the event's own commit")
        if _GIT_REF_SWITCH.search(step.get('run') or ''):
            problems.append(f'{label} switches git to another ref')
    return problems


def workflow_problems(overrides: dict | None = None, step_skips: dict | None = None) -> list:
    """Every reason a production run could be skipped, softened or redirected
    in silence; `overrides` replaces a workflow's text and `step_skips` the
    exception table (the negative controls)."""
    step_skips = STEP_SKIPS if step_skips is None else step_skips
    used_skips = set()
    texts = {name: (_WF / name).read_text(encoding='utf-8') for name in _FILES}
    texts.update(overrides or {})
    docs = {name: _load(text) for name, text in texts.items()}
    problems = list(release_call_problems(texts['release.yml'], texts['supabase-migrate.yml']))
    gated = {(f, j) for f, j in GATED if f in docs}
    protected = set(gated) | {('release.yml', j) for j in _RELEASE_CALLERS} | {
        ('supabase-migrate.yml', 'refuse-unsupported-target')} | {(f, j) for f, j in _W5_JOBS if f in docs}
    for f, j in list(protected):
        protected |= {(f, u) for u in _upstream(docs[f]['jobs'], j)}

    # No continue-on-error where a failure is the signal, job or step.
    for f, j in sorted(protected):
        job = docs[f]['jobs'][j]
        if job.get('continue-on-error') not in (None, False):
            problems.append(f'{f}::{j} has continue-on-error: a failure would read as success')
        for step in job.get('steps') or []:
            if step.get('continue-on-error') not in (None, False):
                problems.append(f"{f}::{j} step {step.get('name') or step.get('uses')!r} has continue-on-error")

    # Never cancelled halfway (the workflow's group and the job's own).
    for f in sorted({f for f, _ in gated} - _CANCEL_EXEMPT):
        for where, conc in [(f, docs[f].get('concurrency'))] + [
                (f'{f}::{j}', docs[f]['jobs'][j].get('concurrency')) for g, j in gated if g == f]:
            if isinstance(conc, dict) and conc.get('cancel-in-progress') not in (None, False):
                problems.append(f'{where}: cancel-in-progress would stop a production run halfway')

    for f, arrivals in _arrivals(texts).items():
        jobs = docs[f]['jobs']
        for label, context, must_run, must_skip in arrivals:
            try:
                results = simulate(docs[f], context)
                for j in sorted(must_run):
                    if results.get(j) != 'success':
                        problems.append(f'{f}, {label}: {j} would be {results.get(j, "missing")}')
                for j in sorted(must_skip):
                    if results.get(j) != 'skipped':
                        problems.append(f'{f}, {label}: {j} would be {results.get(j, "missing")}, not skipped')
                    if j in MAINTENANCE_SELF_GATED and _runs(_expr(jobs[j].get('if')), context, {
                            n: 'success' for n in _as_list(jobs[j].get('needs'))}):
                        problems.append(f'{f}, {label}: {j} would run if its needs ran — '
                                        'its own if: must refuse a maintenance release')
                for g, j in sorted(protected):
                    if g != f or results.get(j) != 'success':
                        continue

                    def may_skip(step_name, g=g, j=j, label=label):
                        if label in step_skips.get((g, j, step_name), {}):
                            used_skips.add((g, j, step_name, label))
                            return True
                        return False

                    problems += [f'{f}, {label}: {p}' for p in _step_problems(j, jobs[j], context, may_skip)]
                for g, j in sorted(gated | {('release.yml', c) for c in _RELEASE_CALLERS + _RELEASE_REPORTERS}
                                   | _W5_JOBS):
                    if g != f or results.get(j) != 'success':
                        continue
                    # A job that did not run in this arrival cannot fail in it.
                    for upstream in sorted(u for u in _upstream(jobs, j) if results.get(u) == 'success'):
                        if simulate(docs[f], context, fail={upstream})[j] != 'skipped':
                            problems.append(f'{f}, {label}: {j} still runs after {upstream} failed')
            except (UnknownName, ValueError) as exc:
                problems.append(f'{f}, {label}: cannot evaluate ({type(exc).__name__}: {exc})')
    for (g, j, step_name), labels in sorted(step_skips.items()):
        for label in sorted(labels):
            if (g, j, step_name, label) not in used_skips:
                problems.append(f'{g}::{j} step {step_name!r}: the exception for „{label}" matches no skip (stale)')
    return problems


class ProductionJobsCannotBeSkippedSilently(unittest.TestCase):
    def test_no_production_run_is_skipped_softened_or_redirected(self):
        self.assertEqual(workflow_problems(), [])

    def test_a_maintenance_tag_deploys_nothing_and_still_ships(self):
        """A tag on release/2.41: no migration, no Railway variable, no Railway
        deploy — and still the images, the installer and the Pi tarball."""
        rel = (_WF / 'release.yml').read_text(encoding='utf-8')
        results = simulate(_load(rel), {**MAINTENANCE_ARRIVAL, **inputs_context(rel, {})})
        self.assertEqual({j for j, r in results.items() if r == 'success'}, MAINTENANCE_RUNS)
        self.assertEqual({j for j, r in results.items() if r == 'skipped'}, MAINTENANCE_SKIPS)

    def test_a_main_tag_runs_exactly_the_cloud_only_jobs(self):
        """C4-00 (owner Q-C13 = b): a tag on main releases the cloud and builds
        no client. This replaced WP-A8's „a main release runs every job"."""
        rel = (_WF / 'release.yml').read_text(encoding='utf-8')
        github, own = RELEASE_ARRIVALS['a cloud-only tag on main']
        results = simulate(_load(rel), {**github, **inputs_context(rel, own)})
        self.assertEqual({j for j, r in results.items() if r == 'success'}, CLOUD_ONLY_RUNS, results)
        self.assertEqual({j for j, r in results.items() if r == 'skipped'}, CLOUD_ONLY_SKIPS, results)

    def test_a_cloud_only_release_cannot_run_w4_w5_w5b(self):
        """Whatever a broken preflight might hand on as the product output, a
        release from main builds no client: only exactly 'true' opens W4, and
        W5 and W5b have no other way in than a W4 that succeeded."""
        rel = (_WF / 'release.yml').read_text(encoding='utf-8')
        doc = _load(rel)
        # 'TRUE' is not in this list ON PURPOSE: GitHub compares strings
        # case-insensitively, so no `if:` can tell 'TRUE' from 'true'. The step
        # never writes it (ReleaseProductIsDecidedByTheMarker: exactly
        # client_build=true or client_build=false, or nothing and the job fails).
        self.assertTrue(_loose_eq('TRUE', 'true'))
        arrivals = {'a tag': {'github.event_name': 'push', 'github.ref': 'refs/tags/v3.0.1'},
                    'a dispatch': {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main'}}
        own = {'a tag': {}, 'a dispatch': {'reason': 'x', 'skip_supabase': False}}
        for value in ('false', '', 'yes', 'cloud-only', 'native', '0', 'null'):
            for label, github in arrivals.items():
                with self.subTest(client_build=value, arrival=label):
                    results = simulate(doc, {**github, 'needs.version-preflight.outputs.maintenance': 'false',
                                             'needs.version-preflight.outputs.client_build': value,
                                             **inputs_context(rel, own[label])})
                    for job in ('docker', 'installer', 'pi-agent-tarball'):
                        self.assertEqual(results[job], 'skipped', (job, results))
        jobs = doc['jobs']
        self.assertIn("needs.version-preflight.outputs.client_build == 'true'", _expr(jobs['docker']['if']))
        self.assertEqual(_as_list(jobs['installer'].get('needs')), ['docker'])
        self.assertIn("needs.docker.result == 'success'", _expr(jobs['installer']['if']))
        self.assertEqual(_as_list(jobs['pi-agent-tarball'].get('needs')), ['installer'])
        self.assertIn("needs.installer.result == 'success'", _expr(jobs['pi-agent-tarball']['if']))

    def test_the_channel_check_is_the_one_step_a_release_may_skip(self):
        """D10b (CI-13): the release-channel check runs only for a release that
        uploads (a tag push that builds the clients). That is ONE named exception
        per arrival, not a softened rule: the maintenance tag still runs it."""
        self.assertEqual(set(STEP_SKIPS), {('release.yml', 'version-preflight', _CHANNEL_STEP)})
        self.assertEqual(set(STEP_SKIPS[('release.yml', 'version-preflight', _CHANNEL_STEP)]),
                         {*RELEASE_ARRIVALS, 'a main tag whose product output is empty'})
        for reason in STEP_SKIPS[('release.yml', 'version-preflight', _CHANNEL_STEP)].values():
            self.assertGreaterEqual(len(reason), 30)
        rel = (_WF / 'release.yml').read_text(encoding='utf-8')
        job = _load(rel)['jobs']['version-preflight']
        (step,) = [s for s in job['steps'] if s.get('name') == _CHANNEL_STEP]
        expr = _expr(step['if'])
        self.assertIn("startsWith(github.ref, 'refs/tags/v')", expr)
        self.assertIn("steps.product.outputs.client_build == 'true'", expr)
        context = {**MAINTENANCE_ARRIVAL, **inputs_context(rel, {})}
        self.assertTrue(evaluate(expr, {**context, **_step_outputs('version-preflight', job, context)},
                                 ALL_SUCCEEDED), 'a maintenance tag uploads: its channel is checked')
        github, own = RELEASE_ARRIVALS['a cloud-only tag on main']
        context = {**github, **inputs_context(rel, own)}
        self.assertFalse(evaluate(expr, {**context, **_step_outputs('version-preflight', job, context)},
                                  ALL_SUCCEEDED))

    def test_a_step_skip_outside_its_exception_turns_it_red(self):
        rel = (_WF / 'release.yml').read_text(encoding='utf-8')
        key = ('release.yml', 'version-preflight', _CHANNEL_STEP)
        # the exception removed: the cloud-only tag's skip is reported again
        without = {key: {k: v for k, v in STEP_SKIPS[key].items() if k != 'a cloud-only tag on main'}}
        self.assertIn(f'release.yml, a cloud-only tag on main: version-preflight step 6 ({_CHANNEL_STEP}) '
                      'is skipped when everything succeeds', workflow_problems(step_skips=without))
        # a stale exception (the maintenance tag never skips the check)
        stale = {key: {**STEP_SKIPS[key], 'a maintenance tag': 'never true: the maintenance tag uploads'}}
        self.assertIn(f"release.yml::version-preflight step {_CHANNEL_STEP!r}: the exception for „a maintenance tag\" "
                      'matches no skip (stale)', workflow_problems(step_skips=stale))
        mutations = {
            'the channel check skipped for a maintenance tag too': (
                'release.yml', "steps.product.outputs.client_build == 'true'",
                "steps.product.outputs.client_build == 'false'"),
            'another preflight step skipped on a dispatch': (
                'release.yml', '      - name: Decide the release mode (main or maintenance)\n',
                '      - name: Decide the release mode (main or maintenance)\n'
                "        if: startsWith(github.ref, 'refs/tags/v')\n"),
            # a job a gated job needs: its steps are checked too (W2's probe)
            'a step of the job W2 needs skipped': (
                'railway-deploy-cloud-api.yml', '      - name: Import + probe\n',
                "      - name: Import + probe\n        if: github.event_name == 'workflow_dispatch'\n"),
        }
        for label, (name, old, new) in mutations.items():
            with self.subTest(label):
                text = rel if name == 'release.yml' else (_WF / name).read_text(encoding='utf-8')
                self.assertEqual(text.count(old), 1, f'{label}: the anchor must be unique')
                self.assertNotEqual(workflow_problems({name: text.replace(old, new, 1)}), [], label)

    def test_every_cloud_job_names_the_maintenance_gate(self):
        """Belt and braces: each cloud job refuses a maintenance release in its
        own `if:`, not only because a job it needs was skipped."""
        jobs = _load((_WF / 'release.yml').read_text(encoding='utf-8'))['jobs']
        for j in MAINTENANCE_SELF_GATED:
            with self.subTest(job=j):
                self.assertIn("needs.version-preflight.outputs.maintenance != 'true'", str(jobs[j].get('if')))
                self.assertIn('version-preflight', _as_list(jobs[j].get('needs')))

    def test_the_simulation_reads_github_rules(self):
        doc = {'jobs': {
            'a': {},
            'b': {'needs': 'a'},
            'c': {'needs': ['a'], 'if': "${{ always() && needs.a.result != 'failure' }}"},
            'd': {'needs': ['b'], 'if': "github.ref == 'x'"},
        }}
        self.assertEqual(simulate(doc, {'github.ref': 'x'}),
                         {'a': 'success', 'b': 'success', 'c': 'success', 'd': 'success'})
        # A failed need skips a plain job; always() decides by its own expression.
        self.assertEqual(simulate(doc, {'github.ref': 'x'}, fail={'a'}),
                         {'a': 'failure', 'b': 'skipped', 'c': 'skipped', 'd': 'skipped'})
        # GitHub: „If you have a chain of dependent jobs, failure() returns true if
        # any ancestor job fails" (verification round R1, CI-11): e has no direct
        # need that failed, only its ancestor a.
        chain = {'jobs': {
            'a': {},
            'b': {'needs': 'a', 'if': 'always()'},
            'e': {'needs': 'b', 'if': 'failure()'},
            'f': {'needs': 'b', 'if': 'success()'},
        }}
        self.assertEqual(simulate(chain, {}, fail={'a'}),
                         {'a': 'failure', 'b': 'success', 'e': 'success', 'f': 'skipped'})
        self.assertEqual(simulate(chain, {}), {'a': 'success', 'b': 'success', 'e': 'skipped', 'f': 'success'})
        # A SKIPPED ancestor makes success() false as well, the implicit one too
        # (GitHub users report it, actions/runner#2205; review CI-13): h needs only
        # g, which ran by its own condition after a was skipped, and h is skipped.
        skipped = {'jobs': {
            'a': {'if': "github.ref == 'never'"},
            'g': {'needs': 'a', 'if': "${{ !cancelled() && needs.a.result == 'skipped' }}"},
            'h': {'needs': 'g'},
            'i': {'needs': 'g', 'if': "${{ !cancelled() && needs.g.result == 'success' }}"},
        }}
        self.assertEqual(simulate(skipped, {'github.ref': 'x'}),
                         {'a': 'skipped', 'g': 'success', 'h': 'skipped', 'i': 'success'})
        # The implicit success() short-circuits: an unknown name behind it is never read.
        self.assertEqual(simulate(doc, {}, fail={'b'})['d'], 'skipped')
        with self.assertRaises(UnknownName):
            simulate(doc, {})

    def test_reading_history_is_not_switching_refs(self):
        for run in ('git fetch --depth=50 origin main', 'git merge-base --is-ancestor "$PROD" HEAD',
                    'git rev-parse HEAD', 'git log -1 --format=%H', 'echo "the git context"'):
            with self.subTest(run=run):
                self.assertIsNone(_GIT_REF_SWITCH.search(run))
        for run in ('git checkout v2.37.0', 'git switch main', 'git -C repo reset --hard x',
                    'git pull origin main', 'git merge other', 'git restore --source=x .'):
            with self.subTest(run=run):
                self.assertIsNotNone(_GIT_REF_SWITCH.search(run))

    def test_the_review_mutations_turn_it_red(self):
        """Each edit the review (2026-11-15) and VD-03 found passing is caught,
        and so are the same edits on the W6 and Railway workflows."""
        read = {name: (_WF / name).read_text(encoding='utf-8') for name in _FILES}
        apply_needs = "    needs: [validate]\n    # SA-13 (2026-11-13): on a public repository or GitHub Enterprise the\n"
        supabase_if = "        !fromJSON(inputs.skip_supabase || 'false')\n"
        supabase_whole = "        github.event_name != 'workflow_dispatch' ||\n" + supabase_if
        w6_set = '      - name: Set GUI auto-update env vars on the cloud-api service\n'
        mutations = {
            # the review of 2026-11-15
            'an if on validate': ('supabase-migrate.yml', '  validate:\n    name: Lint + parse migrations\n',
                                  "  validate:\n    name: Lint + parse migrations\n    if: github.event_name == 'pull_request'\n"),
            'continue-on-error on apply-production': ('supabase-migrate.yml', apply_needs,
                                                      apply_needs + '    continue-on-error: true\n'),
            'another ref checked out in apply-production': ('supabase-migrate.yml', '      - name: Link to production\n',
                                                            '      - name: Use another ref\n        run: git checkout v2.37.0\n'
                                                            '      - name: Link to production\n'),
            'a checkout of another ref in apply-production': (
                'supabase-migrate.yml', '      - name: Link to production\n',
                '      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd  # v6.0.2\n'
                '        with:\n          ref: v2.37.0\n      - name: Link to production\n'),
            'cancel-in-progress on W1': ('supabase-migrate.yml',
                                         '  group: supabase-migrate-production\n  cancel-in-progress: false\n',
                                         '  group: supabase-migrate-production\n  cancel-in-progress: true\n'),
            'W1 skipped by a needs output (whole if)': ('release.yml', supabase_whole,
                                                        '        (' + supabase_whole.strip() + ') &&\n'
                                                        "        needs.version-preflight.outputs.version == ''\n"),
            'W1 skipped by a needs output (last operand)': ('release.yml', supabase_if,
                                                            "        !fromJSON(inputs.skip_supabase || 'false') &&\n"
                                                            "        needs.version-preflight.outputs.version == ''\n"),
            # VD-03
            'apply-production needs the refuse job': ('supabase-migrate.yml', apply_needs,
                                                      apply_needs.replace('[validate]', '[validate, refuse-unsupported-target]')),
            'W2 tolerates a failed W1': ('release.yml', "needs.supabase.result == 'skipped')",
                                         "needs.supabase.result == 'skipped' || needs.supabase.result == 'failure')"),
            'continue-on-error on the refuse step': ('supabase-migrate.yml', '      - name: Refuse\n',
                                                     '      - name: Refuse\n        continue-on-error: true\n'),
            'a step if on the push step': ('supabase-migrate.yml', '      - name: Apply pending migrations\n',
                                           "      - name: Apply pending migrations\n        if: github.event_name == 'workflow_dispatch'\n"),
            'apply-production tolerates a failed validate': (
                'supabase-migrate.yml', "    if: >-\n      ${{\n        (github.event_name == 'push'",
                "    if: >-\n      ${{\n        always() && (github.event_name == 'push'"),
            # the same rules on W6 and the Railway deploys
            'W6: continue-on-error on the set step': ('publish-gui-version.yml', w6_set,
                                                      w6_set + '        continue-on-error: true\n'),
            'W6: a step if on the set step': ('publish-gui-version.yml', w6_set,
                                              w6_set + "        if: github.event_name == 'push'\n"),
            'W6: a checkout of another ref': ('publish-gui-version.yml', '    steps:\n      - name: Check the release',
                                              '    steps:\n      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd  # v6.0.2\n'
                                              '        with:\n          ref: some-branch\n      - name: Check the release'),
            'W6: cancellable': ('publish-gui-version.yml', 'cancel-in-progress: false', 'cancel-in-progress: true'),
            'W6: a job if': ('publish-gui-version.yml', '    environment: production\n',
                             "    environment: production\n    if: github.event_name == 'push'\n"),
            'W2: continue-on-error on deploy': ('railway-deploy-cloud-api.yml', '    needs: [schema-probe]\n',
                                                '    needs: [schema-probe]\n    continue-on-error: true\n'),
            'W2: deploys after a failed probe': ('railway-deploy-cloud-api.yml', '    needs: [schema-probe]\n',
                                                 '    needs: [schema-probe]\n    if: always()\n'),
            'W3: deploy only from the button': ('railway-deploy-teacher-web.yml', '    needs: [prebuild-validate]\n',
                                                "    needs: [prebuild-validate]\n    if: github.event_name == 'workflow_dispatch'\n"),
            # Phase 0, WP-A8: the maintenance mode
            'W1 runs in maintenance': ('release.yml', "        needs.version-preflight.outputs.maintenance != 'true' && (\n"
                                       + supabase_whole + '        )\n', supabase_whole),
            'W2a runs in maintenance': ('release.yml', "    # Not in a maintenance release: its image would be pinned on production.\n"
                                        "    if: needs.version-preflight.outputs.maintenance != 'true'\n", ''),
            'W2b runs in maintenance': ('release.yml', "    # Not in a maintenance release: it writes a production Railway variable.\n"
                                        "    if: needs.version-preflight.outputs.maintenance != 'true'\n", ''),
            'W2 runs in maintenance': ('release.yml', "      && needs.version-preflight.outputs.maintenance != 'true'\n"
                                       "      && (needs.supabase.result", "      && (needs.supabase.result"),
            'no images in maintenance': ('release.yml', _DOCKER_IF, "    if: always() && needs.teacher-web.result == 'success'\n"),
            'docker after a failed preflight': ('release.yml', "      && needs.version-preflight.result == 'success'\n"
                                                "      && (needs.teacher-web.result", "      && (needs.teacher-web.result"),
            # Spec C, C4-00: the cloud-only release from main
            'W4 runs in a cloud-only release': ('release.yml', _DOCKER_CLIENT_GATE, ''),
            'clients on an empty mode': ('release.yml', _DOCKER_CLIENT_GATE,
                                         _DOCKER_CLIENT_GATE.replace("== 'true'", "!= 'false'")),
            'the cloud half skipped': ('release.yml', "      && needs.trainer-image-var.result == 'success'\n",
                                       "      && needs.trainer-image-var.result == 'success'\n"
                                       "      && needs.version-preflight.outputs.client_build == 'true'\n"),
            'the cloud summary after a failed W3': ('release.yml', "      && needs.teacher-web.result == 'success'\n", ''),
            'no cloud-only summary': ('release.yml', "      && needs.version-preflight.outputs.client_build == 'false'\n",
                                      "      && needs.version-preflight.outputs.client_build == 'true'\n"),
        }
        for label, (name, old, new) in mutations.items():
            with self.subTest(label):
                self.assertEqual(read[name].count(old), 1, f'{label}: the anchor must be unique')
                mutated = read[name].replace(old, new, 1)
                _load(mutated)  # still valid YAML
                self.assertNotEqual(workflow_problems({name: mutated}), [], label)

    def test_the_installer_mutations_turn_it_red(self):
        """W5 (P19b): on a tag the build and the publish job run, every step of them runs, the publish job
        never runs after a failed build and nothing in them may fail green."""
        self.assertEqual({j for f, j in _W5_JOBS if f == 'release-installer.yml'},
                         set(_load((_WF / 'release-installer.yml').read_text(encoding='utf-8'))['jobs']))
        self.assertEqual({j for f, j in _W5_JOBS if f == 'installer-build.yml'},
                         set(_load((_WF / 'installer-build.yml').read_text(encoding='utf-8'))['jobs']))
        publish_needs = '    needs: build\n'
        check = '      - name: Check the installer against the SHA-256 the build recorded\n'
        rootfs_check = '      - name: Check the rootfs against the SHA-256 its job recorded\n'
        mutations = {
            'the publish job skipped': ('release-installer.yml', publish_needs, publish_needs + '    if: false\n'),
            'the publish job only on a dispatch': ('release-installer.yml', publish_needs,
                                                   publish_needs + "    if: github.event_name == 'workflow_dispatch'\n"),
            'the publish job after a failed build': ('release-installer.yml', publish_needs,
                                                     publish_needs + '    if: always()\n'),
            'the publish job may fail green': ('release-installer.yml', publish_needs,
                                               publish_needs + '    continue-on-error: true\n'),
            'the check skipped': ('release-installer.yml', check, check + '        if: false\n'),
            'the check may fail green': ('release-installer.yml', check, check + '        continue-on-error: true\n'),
            'the attach only off a tag': ('release-installer.yml',
                                          "        if: startsWith(github.ref, 'refs/tags/v')\n        uses: softprops",
                                          "        if: startsWith(github.ref, 'refs/heads/')\n        uses: softprops"),
            'the build skipped': ('release-installer.yml', '    uses: ./.github/workflows/installer-build.yml\n',
                                  "    if: github.event_name == 'workflow_dispatch'\n"
                                  '    uses: ./.github/workflows/installer-build.yml\n'),
            'the rootfs job skipped on a tag': ('installer-build.yml', '  build-rootfs:\n',
                                                "  build-rootfs:\n    if: github.event_name == 'schedule'\n"),
            'the installer after a failed rootfs': ('installer-build.yml', '    needs: build-rootfs\n',
                                                    '    needs: build-rootfs\n    if: always()\n'),
            'the installer job may fail green': ('installer-build.yml', '    needs: build-rootfs\n',
                                                 '    needs: build-rootfs\n    continue-on-error: true\n'),
            'the rootfs check skipped': ('installer-build.yml', rootfs_check, rootfs_check + '        if: false\n'),
            'the .exe never uploaded': ('installer-build.yml', '${{ !inputs.skip-upload }}', '${{ inputs.skip-upload }}'),
        }
        for label, (name, old, new) in mutations.items():
            with self.subTest(label):
                text = (_WF / name).read_text(encoding='utf-8')
                self.assertEqual(text.count(old), 1, f'{label}: the anchor must be unique')
                mutated = text.replace(old, new, 1)
                _load(mutated)  # still valid YAML
                self.assertNotEqual(workflow_problems({name: mutated}), [], label)

# The line C4-00 appends to docker's `if:` (after WP-A8's five lines).
_DOCKER_CLIENT_GATE = "      && needs.version-preflight.outputs.client_build == 'true'\n"

_DOCKER_IF = ("    if: >-\n"
              "      always()\n"
              "      && needs.version-preflight.result == 'success'\n"
              "      && (needs.teacher-web.result == 'success'\n"
              "          || (needs.version-preflight.outputs.maintenance == 'true'\n"
              "              && needs.teacher-web.result == 'skipped'))\n")


# ── W4 refuses a hand dispatch on main (owner decision D10a, review CI-13) ───

_DOCKER_PUBLISH = 'docker-publish.yml'
_REFUSE_MAIN = 'refuse-main-dispatch'
# The jobs that build, push and smoke the robot images.
_DOCKER_BUILD_JOBS = ('dirty-tree-guard', 'base-digest-check', 'build', 'retag', 'versions-env', 'smoke-test')


def _refusal_step(job: dict) -> dict | None:
    steps = [s for s in job.get('steps') or [] if re.search(r'(?m)^\s*exit 1\s*$', s.get('run') or '')]
    return steps[0] if len(steps) == 1 else None


def docker_publish_problems(text: str | None = None) -> list:
    """Why docker-publish.yml would build on main, or refuse a release, or [].

    Inside a reusable workflow `github.event_name` and `github.ref` are the
    CALLER's, so release.yml's call on a maintenance tag arrives as a push of
    that tag (or, for release.yml dispatched by hand on release/2.41, as a
    dispatch of that branch), and only a hand dispatch of this file on main
    arrives as a dispatch of refs/heads/main. The refusal job fails exactly
    when its refusing step's `if:` holds."""
    text = (_WF / _DOCKER_PUBLISH).read_text(encoding='utf-8') if text is None else text
    doc = _load(text)
    jobs = doc['jobs']
    if _REFUSE_MAIN not in jobs:
        return [f'{_DOCKER_PUBLISH} has no {_REFUSE_MAIN} job']
    problems = []
    for name in jobs:
        if name != _REFUSE_MAIN and _REFUSE_MAIN not in _upstream(jobs, name):
            problems.append(f'{name} does not wait for {_REFUSE_MAIN}: it could build beside the refusal')
    step = _refusal_step(jobs[_REFUSE_MAIN])
    if step is None:
        return problems + [f'{_REFUSE_MAIN} has no single step that fails the run']
    dispatch = {'cleanup_dirty_tags': False, 'reason': 'x'}
    arrivals = [
        ('a hand dispatch on main',
         {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/main',
          **inputs_context(text, dispatch)}, True),
        ('a maintenance tag (release.yml calls it)',
         {'github.event_name': 'push', 'github.ref': 'refs/tags/v2.41.5', **inputs_context(text, {})}, False),
        ('a maintenance release dispatched on release/2.41 (release.yml calls it)',
         {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/release/2.41',
          **inputs_context(text, {})}, False),
        ('a hand dispatch on release/2.41',
         {'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/release/2.41',
          **inputs_context(text, dispatch)}, False),
    ]
    for label, context, refused in arrivals:
        try:
            if simulate(doc, context)[_REFUSE_MAIN] != 'success':
                problems.append(f'{label}: {_REFUSE_MAIN} does not run, so it judges nothing')
                continue
            expr = _expr(step.get('if'))
            fails = expr is None or bool(evaluate(expr, context, ALL_SUCCEEDED))
            if fails != refused:
                problems.append(f'{label}: the refusal would {"pass" if refused else "fail"} it')
            results = simulate(doc, context, fail={_REFUSE_MAIN} if fails else ())
            for j in sorted(set(jobs) - {_REFUSE_MAIN}):
                if refused and results[j] != 'skipped':
                    problems.append(f'{label}: {j} would be {results[j]}')
            for j in _DOCKER_BUILD_JOBS:
                if not refused and results.get(j) != 'success':
                    problems.append(f'{label}: {j} would be {results.get(j, "missing")}')
        except (UnknownName, ValueError) as exc:
            problems.append(f'{label}: cannot evaluate ({type(exc).__name__}: {exc})')
    return problems


class DockerPublishRefusesADispatchOnMain(unittest.TestCase):
    """D10a (CI-13): main's WSL sources are frozen since C4-00, so W4 refuses a
    hand dispatch on main (the run fails at its first job and nothing builds),
    while release.yml's call on a maintenance tag still builds every image."""

    def test_main_is_refused_and_a_maintenance_release_still_builds(self):
        self.assertEqual(docker_publish_problems(), [])

    def test_the_review_mutations_turn_it_red(self):
        text = (_WF / _DOCKER_PUBLISH).read_text(encoding='utf-8')
        refuse_if = "        if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'\n"
        refusal = '  refuse-main-dispatch:\n    name: Refuse a hand dispatch on main\n'
        mutations = {
            # the reusable-workflow trap: inside a call the event is never workflow_call
            'keyed on workflow_call': (refuse_if, refuse_if.replace("'workflow_dispatch'", "'workflow_call'")),
            'refuses every dispatch': (refuse_if, "        if: github.event_name == 'workflow_dispatch'\n"),
            'refuses nothing': (refuse_if, refuse_if.replace("'refs/heads/main'", "'refs/heads/master'")),
            'refuses always': (refuse_if, ''),
            'the guard no longer waits': ("  dirty-tree-guard:\n    needs: [refuse-main-dispatch]\n",
                                          "  dirty-tree-guard:\n"),
            'the digest check no longer waits': ("  base-digest-check:\n    needs: [refuse-main-dispatch]\n",
                                                 "  base-digest-check:\n"),
            'the refusal does not fail': ('nothing was built or pushed."\n          exit 1\n',
                                          'nothing was built or pushed."\n          exit 0\n'),
            # a job-level if leaves a skipped ancestor: retag and smoke-test skip in a release
            'the refusal judged by a job-level if': (
                refusal, refusal + "    if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'\n"),
        }
        for label, (old, new) in mutations.items():
            with self.subTest(label):
                self.assertEqual(text.count(old), 1, f'{label}: the anchor must be unique')
                mutated = text.replace(old, new, 1)
                _load(mutated)  # still valid YAML
                self.assertNotEqual(docker_publish_problems(mutated), [], label)


# ── The release mode is decided by git ancestry (Phase 0, WP-A8) ────────────

_MODE_STEP = 'Decide the release mode (main or maintenance)'


def _git(cwd, *args):
    env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid',
           'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    return subprocess.run(['git', *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


class ReleaseModeIsDecidedByAncestry(unittest.TestCase):
    """version-preflight's mode step, run under bash against a real history:
    main A - B - C; release/2.41 from B with D; feature from A with E. A clone,
    so the refs are refs/remotes/origin/* like a fetch-depth: 0 checkout's."""

    @classmethod
    def setUpClass(cls):
        doc = _load((_WF / 'release.yml').read_text(encoding='utf-8'))
        cls.job = doc['jobs']['version-preflight']
        names = [s.get('name') for s in cls.job['steps']]
        cls.names = names
        cls.step = cls.job['steps'][names.index(_MODE_STEP)] if _MODE_STEP in names else None
        if not (shutil.which('git') and shutil.which('bash')):
            return
        cls.root = tempfile.mkdtemp(prefix='release-mode-')
        origin = os.path.join(cls.root, 'origin')
        os.makedirs(origin)
        _git(origin, 'init', '-q', '-b', 'main')
        cls.sha = {}
        for name in ('A', 'B', 'C'):
            _git(origin, 'commit', '-q', '--allow-empty', '-m', name)
            cls.sha[name] = _git(origin, 'rev-parse', 'HEAD')
        _git(origin, 'checkout', '-q', '-b', 'release/2.41', cls.sha['B'])
        _git(origin, 'commit', '-q', '--allow-empty', '-m', 'D')
        cls.sha['D'] = _git(origin, 'rev-parse', 'HEAD')
        _git(origin, 'checkout', '-q', '-b', 'feature', cls.sha['A'])
        _git(origin, 'commit', '-q', '--allow-empty', '-m', 'E')
        cls.sha['E'] = _git(origin, 'rev-parse', 'HEAD')
        _git(origin, 'checkout', '-q', 'main')
        cls.origin = origin

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, 'root', None):
            shutil.rmtree(cls.root, ignore_errors=True)

    def _clone(self):
        d = tempfile.mkdtemp(dir=self.root)
        _git(self.root, 'clone', '-q', self.origin, d)
        return d

    def _run(self, checkout, sha):
        # `bash -e`, as GitHub runs a step with no `shell:` (`bash -e {0}`): without -e the
        # step passed here while every maintenance tag stopped at it (v2.41.10, 2026-12-12).
        self.assertIsNotNone(self.step, f'version-preflight has no step {_MODE_STEP!r}')
        out = os.path.join(tempfile.mkdtemp(dir=self.root), 'github_output')
        open(out, 'w').close()
        env = {**os.environ, 'GITHUB_SHA': sha, 'GITHUB_OUTPUT': out,
               'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        proc = subprocess.run(['bash', '-e', '-c', self.step['run']], cwd=checkout, env=env,
                              capture_output=True, text=True)
        with open(out) as fh:
            return proc.returncode, proc.stdout + proc.stderr, fh.read()

    def _needs_tools(self):
        if not (shutil.which('git') and shutil.which('bash')):
            self.skipTest('needs git and bash')

    def test_a_commit_on_main_is_a_normal_release(self):
        self._needs_tools()
        clone = self._clone()
        for name in ('C', 'B', 'A'):
            with self.subTest(commit=name):
                rc, log, output = self._run(clone, self.sha[name])
                self.assertEqual(rc, 0, log)
                self.assertEqual(output, 'maintenance=false\n')
                self.assertIn('Release mode: maintenance=false', log)

    def test_a_commit_only_on_a_release_branch_is_a_maintenance_release(self):
        self._needs_tools()
        rc, log, output = self._run(self._clone(), self.sha['D'])
        self.assertEqual(rc, 0, log)
        self.assertEqual(output, 'maintenance=true\n')

    def test_a_commit_on_neither_builds_nothing(self):
        self._needs_tools()
        for label, sha in (('a feature branch', self.sha['E']), ('an unknown commit', 'ab' * 20)):
            with self.subTest(label):
                rc, log, output = self._run(self._clone(), sha)
                self.assertEqual(rc, 1, log)
                self.assertIn('::error::', log)
                self.assertEqual(output, '', 'no mode is written when none was decided')

    def test_a_checkout_without_origin_main_builds_nothing(self):
        self._needs_tools()
        clone = self._clone()
        _git(clone, 'update-ref', '-d', 'refs/remotes/origin/main')
        rc, log, output = self._run(clone, self.sha['C'])
        self.assertEqual(rc, 1, log)
        self.assertIn('::error::', log)
        self.assertEqual(output, '')

    def test_the_step_and_its_job_have_the_shape_the_decision_needs(self):
        self.assertIsNotNone(self.step, f'version-preflight has no step {_MODE_STEP!r}')
        self.assertEqual(self.step.get('id'), 'mode')
        self.assertNotIn('if', self.step)
        self.assertNotIn('continue-on-error', self.step)
        self.assertNotIn('${{', self.step['run'], 'no expression inside run (zizmor)')
        order = self.names
        self.assertLess(order.index('Assert the pushed tag matches the VERSION file'), order.index(_MODE_STEP))
        self.assertLess(order.index(_MODE_STEP),
                        order.index('Assert the public release channel is usable (tag pushes only)'))
        checkout = next(s for s in self.job['steps'] if str(s.get('uses', '')).startswith('actions/checkout@'))
        self.assertEqual(checkout.get('with', {}).get('fetch-depth'), 0)
        self.assertIs(checkout.get('with', {}).get('persist-credentials'), False)
        self.assertEqual(self.job['outputs'].get('maintenance'), '${{ steps.mode.outputs.maintenance }}')


# ── What a release builds is decided by the committed marker (C4-00) ───────

_PRODUCT_STEP = 'Decide what this release builds (clients, or the cloud only)'
_MARKER = '.github/release-mode'


class ReleaseProductIsDecidedByTheMarker(unittest.TestCase):
    """version-preflight's step `product`, run under bash in a temporary
    directory: a maintenance release builds the clients whatever the marker
    says; a release from main builds the cloud only, and only when the marker
    holds exactly `cloud-only` and VERSION is 3.0.0 or higher. Anything else
    fails the step, writes no output and so releases nothing."""

    @classmethod
    def setUpClass(cls):
        doc = _load((_WF / 'release.yml').read_text(encoding='utf-8'))
        cls.job = doc['jobs']['version-preflight']
        cls.names = [s.get('name') for s in cls.job['steps']]
        cls.step = cls.job['steps'][cls.names.index(_PRODUCT_STEP)] if _PRODUCT_STEP in cls.names else None

    def _run(self, maintenance, marker, file_version='3.0.1'):
        """(rc, log, GITHUB_OUTPUT) of the step; `marker` None = no marker file."""
        self.assertIsNotNone(self.step, f'version-preflight has no step {_PRODUCT_STEP!r}')
        if not shutil.which('bash'):
            self.skipTest('needs bash')
        root = tempfile.mkdtemp(prefix='release-product-')
        self.addCleanup(shutil.rmtree, root, True)
        if marker is not None:
            os.makedirs(os.path.join(root, '.github'))
            with open(os.path.join(root, _MARKER), 'w', encoding='utf-8') as fh:
                fh.write(marker)
        out = os.path.join(root, 'github_output')
        open(out, 'w').close()
        env = {'PATH': os.environ.get('PATH', ''), 'GITHUB_OUTPUT': out,
               'MAINTENANCE': maintenance, 'FILE_VERSION': file_version}
        proc = subprocess.run(['bash', '-e', '-c', self.step['run']], cwd=root, env=env,
                              capture_output=True, text=True)
        with open(out, encoding='utf-8') as fh:
            return proc.returncode, proc.stdout + proc.stderr, fh.read()

    def _refused(self, *args, **kwargs):
        rc, log, output = self._run(*args, **kwargs)
        self.assertEqual(rc, 1, log)
        self.assertEqual(sum('::error::' in line for line in log.splitlines()), 1, log)
        self.assertEqual(output, '', 'no product is written when none was decided')

    def test_a_maintenance_release_builds_the_clients_whatever_the_marker(self):
        for marker in (None, '', 'cloud-only\n', 'native\n', 'Cloud-Only'):
            with self.subTest(marker=marker):
                rc, log, output = self._run('true', marker, file_version='2.41.10')
                self.assertEqual(rc, 0, log)
                self.assertEqual(output, 'client_build=true\n')

    def test_a_release_from_main_builds_the_cloud_only(self):
        for marker in ('cloud-only\n', 'cloud-only', '  cloud-only  \n\n'):
            with self.subTest(marker=marker):
                rc, log, output = self._run('false', marker)
                self.assertEqual(rc, 0, log)
                self.assertEqual(output, 'client_build=false\n')
                self.assertIn('cloud only', log)

    def test_a_maintenance_release_with_a_3_x_version_releases_nothing(self):
        """Verification round R1, CI-7: a release/* branch cut from main after
        3.0.0 never builds the frozen WSL product as 3.x (every 2.41.x PC would
        take it and never accept a 2.41.x update again)."""
        for version in ('3.0.0', '3.0.1', '10.1.0', 'x.0.0', ''):
            for marker in (None, 'cloud-only\n'):
                with self.subTest(version=version, marker=marker):
                    self._refused('true', marker, file_version=version)

    def test_a_missing_or_unknown_marker_releases_nothing(self):
        for marker in (None, '', 'native\n', 'cloud-only\nnative\n', 'Cloud-Only\n', 'cloud_only\n'):
            with self.subTest(marker=marker):
                self._refused('false', marker)

    def test_an_undecided_mode_releases_nothing(self):
        for maintenance in ('', 'maybe', 'TRUE', 'False'):
            with self.subTest(maintenance=maintenance):
                self._refused(maintenance, 'cloud-only\n')

    def test_a_2_x_version_on_main_releases_nothing(self):
        for version in ('2.41.5', '2.99.0', 'x.0.0', ''):
            with self.subTest(version=version):
                self._refused('false', 'cloud-only\n', file_version=version)

    def test_the_step_and_its_job_have_the_shape_the_decision_needs(self):
        self.assertIsNotNone(self.step, f'version-preflight has no step {_PRODUCT_STEP!r}')
        self.assertEqual(self.step.get('id'), 'product')
        self.assertNotIn('if', self.step)
        self.assertNotIn('continue-on-error', self.step)
        self.assertNotIn('${{', self.step['run'], 'no expression inside run (zizmor)')
        self.assertEqual(self.step.get('env'), {'MAINTENANCE': '${{ steps.mode.outputs.maintenance }}',
                                                'FILE_VERSION': '${{ steps.version.outputs.version }}'})
        self.assertEqual(self.names.index(_PRODUCT_STEP), self.names.index(_MODE_STEP) + 1,
                         'directly after the mode step')
        self.assertEqual(self.job['outputs'].get('client_build'), '${{ steps.product.outputs.client_build }}')


class CiRunsOnReleaseBranches(unittest.TestCase):
    """ci.yml validates a release/* branch exactly like main, so a fix on
    release/2.41 is tested before its maintenance tag."""

    def test_push_and_pull_request_cover_main_and_release_branches(self):
        on = _triggers(_load((_WF / 'ci.yml').read_text(encoding='utf-8')))
        for event in ('push', 'pull_request'):
            with self.subTest(event=event):
                self.assertEqual(on[event].get('branches'), ['main', 'release/**'])
                self.assertNotIn('paths', on[event])
                self.assertNotIn('paths-ignore', on[event])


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
        # CLAUDE.md states Rule §6 as a rule; its W6 bullet lives in the path-scoped
        # rule file .claude/rules/rule-6-ci-cd-pipeline.md (2026-12-13).
        for rel in ('docs/deploy/DEPLOY.md', 'docs/deploy/MERGE-CHECKLIST.md',
                    'docs/deploy/PRIVATE-REPOSITORY.md', 'CLAUDE.md',
                    '.claude/rules/rule-6-ci-cd-pipeline.md'):
            with self.subTest(doc=rel):
                self.assertIn('publish-gui-version.yml', (root / rel).read_text(encoding='utf-8'))

if __name__ == '__main__':
    unittest.main()
