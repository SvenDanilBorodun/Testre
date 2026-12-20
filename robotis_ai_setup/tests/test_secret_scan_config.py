# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The secret scan's configuration: a value allowlist, one pin, a pre-push hook.

- `.gitleaks.toml` keeps every default rule (`[extend] useDefault = true`) and allows
  exactly the benign VALUES of BENIGN, only on the default `generic-api-key` rule, by an
  anchored regex on the secret, never by path: a real secret pasted into a test still
  fails. The allowlist sits on the extended rule itself because the pinned 8.28.0
  ignores a global `[[allowlists]]` entry's `targetRules` for an extended default rule.
- Each allowlist regex matches its benign value and none of a realistic fake of the same
  rule class (random base64 and hex of the same shapes), so it cannot swallow a real key.
- `.github/gitleaks.pin` is the one version and the sha256 of each release asset; ci.yml's secret-scan and
  secret-scan-nightly.yml install from it (`.github/scripts/install_gitleaks.sh`) and name no version of their own.
- ci.yml scans a pull request over its own commits, `--diff-merges=remerge <base>..<head>`: every commit the pull
  request brings, also one brought in through a merge's second parent (never `--first-parent`, which skipped those:
  verifier V-CI, VC-1), none of the base branch's, and of every merge commit what its own resolution adds beyond
  git's automatic re-merge (`--diff-merges=remerge`, git 2.36+: without it no scan read a merge's resolution,
  RVC-3); run here on a real git history. Both ends must resolve to commits first, because gitleaks scans nothing
  and passes on a revision git cannot resolve (VC-3; the step is run here with a stand-in gitleaks). A push scans
  the full history of every fetched ref the same way, and so does the nightly workflow, on a schedule and by hand,
  read-only (owner Q8, 2026-12-15). Neither job, nor the nightly's steps, carries a condition that could skip a
  scan (the two ci.yml scan steps split by event, exactly), the nightly's cron is the pinned one, nothing may
  continue on an error, and the installer refuses a git older than 2.36 and checks the sha256 before it unpacks,
  with nothing that swallows a failure (VC-6, RVC-3, RVC-4).
- Both scan jobs run `TheRealBinary` with the installed binary right after the install, on every event, with
  `EDUBOTICS_REQUIRE_GITLEAKS=1`, so a missing or wrong binary fails instead of skipping (VC-7): the allowlist is
  proven with the pinned version in CI, and a pin move that changes its meaning fails there. Its fakes are FIXED
  values derived from a seed (`_self_test_fakes`), each proven flagged by the pinned 8.28.0: a random value was
  missed in about 4 % of draws (RVC-2), and a self-test that flakes teaches people to re-run a gate.
- `.githooks/pre-push` reads that pin and refuses a push whose commits gitleaks flags (merge resolutions
  included, `--diff-merges=remerge`; a git older than 2.36 is refused, never scanned around):
  driven here with a stand-in gitleaks on PATH (it reports the pinned version and
  records the range it was asked to scan), so the range rules hold on every platform;
  and with no gitleaks on PATH, through its download path with a stand-in `curl`: a
  download whose sha256 the pin does not name is never unpacked or run, a failed
  download refuses, a pinned one is unpacked and run.
- `.gitleaksignore`: every fingerprint line sits under a comment block numbered
  uniquely, in order.

With the pinned binary available (`EDUBOTICS_GITLEAKS`, or a `gitleaks` on PATH that
reports the pinned version) `TheRealBinary` scans temp files; without it the class skips,
unless `EDUBOTICS_REQUIRE_GITLEAKS=1` (the CI scan jobs) makes that a failure. The module
imports PyYAML only where a test reads a workflow, so the class also runs on a runner's
bare python3.
"""
import base64
import hashlib
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / '.gitleaks.toml'
PIN = REPO / '.github' / 'gitleaks.pin'
HOOK = REPO / '.githooks' / 'pre-push'
IGNORE = REPO / '.gitleaksignore'
CI = REPO / '.github' / 'workflows' / 'ci.yml'
NIGHTLY = REPO / '.github' / 'workflows' / 'secret-scan-nightly.yml'
INSTALL = REPO / '.github' / 'scripts' / 'install_gitleaks.sh'
PR_RANGE = '--log-opts="--diff-merges=remerge ${BASE_SHA}..${HEAD_SHA}"'
FULL_SCAN = ('/tmp/gitleaks git --no-banner --redact '
             '--log-opts="--full-history --all --diff-filter=tuxdb --diff-merges=remerge" .')
NIGHTLY_CRON = '41 2 * * *'
SELF_TEST = ('EDUBOTICS_GITLEAKS=/tmp/gitleaks EDUBOTICS_REQUIRE_GITLEAKS=1 python3 -I -m unittest discover '
             '-s robotis_ai_setup/tests -p test_secret_scan_config.py -k TheRealBinary -v')

# The benign values, built at run time so this file never carries them as a literal.
RFC6455_SAMPLE = base64.b64encode(b'the sample nonce').decode('ascii')
HANDSHAKE_WORD = ''.join('0123456789abcdef'[i % 16] for i in range(32))
BENIGN = (RFC6455_SAMPLE, HANDSHAKE_WORD)
ASSETS = ('linux_x64', 'linux_arm64', 'darwin_x64', 'darwin_arm64', 'windows_x64')
ZERO = '0' * 40


def _fakes():
    """Realistic secrets of the generic-api-key class in the benign values' shapes."""
    out = []
    for _ in range(50):
        out.append(base64.b64encode(secrets.token_bytes(16)).decode('ascii'))   # 24 chars, '==' tail
        out.append(base64.b64encode(secrets.token_bytes(30)).decode('ascii'))   # 40 chars
        out.append(secrets.token_hex(16))                                        # 32 hex
    return out


def _self_test_fakes():
    """``{label: (key, value)}``: the self-test's secrets, FIXED values derived from a seed at run time (this file
    never holds one as a literal), each of a shape the pinned 8.28.0's default rules flag every time (checked:
    `gitleaks dir` exit 9 for each). A random base64 value was missed in about 4 % of draws (RVC-2):
    generic-api-key's secret group cannot start with `+` or `/`, and its stopwords drop a value holding a word
    such as `side` or `meta`. The 24-character `==` and the 32-hex fakes are the benign values' own shapes, so
    the allowlist is shown not to swallow its class."""
    digest = hashlib.sha256(b'edubotics secret-scan self-test').digest()
    return {
        'generic, 40 base64': ('api_key', base64.b64encode(digest[:30]).decode('ascii')),
        'generic, 24 base64 with ==': ('api_key', base64.b64encode(digest[:16]).decode('ascii')),
        'generic, 32 hex': ('api_key', digest.hex()[:32]),
        'GitHub token': ('GITHUB_TOKEN',
                         'ghp_' + hashlib.sha256(b'edubotics secret-scan self-test: github').hexdigest()[:36]),
    }


def _yaml():
    import yaml  # noqa: PLC0415 - only the workflow tests need it; TheRealBinary runs on a bare python3 in CI
    return yaml


def _pin():
    out = {}
    for line in PIN.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            k, _, v = line.partition('=')
            out[k] = v
    return out


def _allowlists():
    cfg = tomllib.loads(CONFIG.read_text(encoding='utf-8'))
    return cfg, [a for r in cfg.get('rules', []) for a in r.get('allowlists', [])]


class TheValueAllowlist(unittest.TestCase):
    def test_the_defaults_stay_and_only_generic_api_key_is_extended(self):
        cfg, lists = _allowlists()
        self.assertIs(cfg['extend']['useDefault'], True)
        self.assertNotIn('path', cfg['extend'])
        self.assertNotIn('allowlists', cfg, 'no global allowlist: 8.28.0 would apply it to every rule')
        self.assertNotIn('allowlist', cfg)
        self.assertEqual([r['id'] for r in cfg.get('rules', [])], ['generic-api-key'])
        self.assertEqual(set(cfg['rules'][0]), {'id', 'allowlists'}, 'the rule keeps the default pattern')
        self.assertTrue(lists)
        for a in lists:
            with self.subTest(allowlist=a.get('description')):
                self.assertEqual(a.get('regexTarget', 'secret'), 'secret')
                self.assertLessEqual(set(a), {'description', 'regexTarget', 'regexes'},
                                     'values only: never paths, commits or stopwords')

    def test_each_regex_is_anchored_and_matches_exactly_one_benign_value(self):
        _, lists = _allowlists()
        regexes = [r for a in lists for r in a['regexes']]
        self.assertEqual(len(regexes), len(BENIGN))
        for rx in regexes:
            with self.subTest(regex=rx):
                self.assertTrue(rx.startswith('^') and rx.endswith('$'), 'anchored: the whole secret')
                self.assertEqual([v for v in BENIGN if re.fullmatch(rx, v)], [v for v in BENIGN
                                                                               if re.search(rx, v)])
                self.assertEqual(len([v for v in BENIGN if re.search(rx, v)]), 1)
        for value in BENIGN:
            with self.subTest(value=value[:6]):
                self.assertTrue(any(re.search(rx, value) for rx in regexes))

    def test_no_regex_swallows_a_realistic_fake(self):
        _, lists = _allowlists()
        regexes = [r for a in lists for r in a['regexes']]
        for fake in _fakes():
            for rx in regexes:
                self.assertIsNone(re.search(rx, fake), (rx, fake))
                self.assertIsNone(re.search(rx, 'api_key = "%s"' % fake))


class ThePin(unittest.TestCase):
    def test_the_pin_names_a_version_and_every_asset(self):
        pin = _pin()
        self.assertRegex(pin['VERSION'], r'^\d+\.\d+\.\d+$')
        for asset in ASSETS:
            with self.subTest(asset=asset):
                self.assertRegex(pin['SHA256_' + asset], r'^[0-9a-f]{64}$')
        self.assertEqual(set(pin), {'VERSION'} | {'SHA256_' + a for a in ASSETS})

    def test_both_workflows_install_from_the_pin_and_name_no_version_of_their_own(self):
        script = INSTALL.read_text(encoding='utf-8')
        self.assertIn("VERSION=\"$(sed -n 's/^VERSION=//p' \"$pin\")\"", script)
        self.assertIn("SHA256=\"$(sed -n 's/^SHA256_linux_x64=//p' \"$pin\")\"", script)
        self.assertIn('sha256sum -c -', script)
        self.assertLess(script.index('sha256sum -c -'), script.index('tar -C /tmp'))
        for workflow in (CI, NIGHTLY):
            with self.subTest(workflow=workflow.name):
                steps = _scan_job(workflow)['steps']
                self.assertIn('bash .github/scripts/install_gitleaks.sh', [s.get('run') for s in steps])
                self.assertNotRegex(_yaml().safe_dump(steps), r'\b8\.\d+\.\d+\b|[0-9a-f]{64}')

    def test_the_installer_checks_the_sha256_before_it_unpacks_and_swallows_nothing(self):
        script = INSTALL.read_text(encoding='utf-8')
        self.assertIn('\nset -euo pipefail\n', script)
        self.assertIn('\necho "${SHA256}  /tmp/gitleaks.tar.gz" | sha256sum -c -\n', script)
        for swallow in ('|| true', '|| :', 'set +e', 'set +o pipefail'):
            with self.subTest(swallow=swallow):
                self.assertNotIn(swallow, script)


def _scan_job(path):
    return _yaml().safe_load(path.read_text(encoding='utf-8'))['jobs']['secret-scan']


def _pr_step():
    (pr,) = [s for s in _scan_job(CI)['steps'] if s.get('if') == "github.event_name == 'pull_request'"]
    return pr


class TheScans(unittest.TestCase):
    def test_a_pull_request_is_scanned_over_its_own_commits_only(self):
        pr = _pr_step()
        self.assertEqual(pr['env'], {'BASE_SHA': '${{ github.event.pull_request.base.sha }}',
                                     'HEAD_SHA': '${{ github.event.pull_request.head.sha }}'})
        self.assertEqual(pr['run'].strip().splitlines()[-1], '/tmp/gitleaks git --no-banner --redact %s .' % PR_RANGE)

    def test_neither_scan_job_continues_on_an_error(self):
        for workflow in (CI, NIGHTLY):
            job = _scan_job(workflow)
            with self.subTest(workflow=workflow.name):
                self.assertNotIn('continue-on-error', job)
                for step in job['steps']:
                    self.assertNotIn('continue-on-error', step, step.get('name'))

    def test_both_jobs_prove_the_allowlist_with_the_installed_binary_before_scanning(self):
        for workflow in (CI, NIGHTLY):
            steps = _scan_job(workflow)['steps']
            with self.subTest(workflow=workflow.name):
                runs = [s.get('run', '').strip() for s in steps]
                install = runs.index('bash .github/scripts/install_gitleaks.sh')
                self_test = [s for s in steps if s.get('run', '').strip() == SELF_TEST]
                self.assertEqual(len(self_test), 1)
                self.assertNotIn('if', self_test[0], 'on every event')
                self.assertEqual(steps.index(self_test[0]), install + 1, 'right after the install')
                scans = [i for i, r in enumerate(runs) if r.startswith('/tmp/gitleaks') or '\n/tmp/gitleaks' in r]
                self.assertTrue(scans)
                self.assertGreater(min(scans), install + 1)

    def test_a_push_scans_the_full_history(self):
        steps = _scan_job(CI)['steps']
        (full,) = [s for s in steps if s.get('if') == "github.event_name != 'pull_request'"]
        self.assertEqual(full['run'].strip(), FULL_SCAN)
        triggers = _yaml().safe_load(CI.read_text(encoding='utf-8'))[True]
        self.assertEqual(triggers['push']['branches'], ['main', 'release/**'])
        self.assertEqual(steps[0]['with']['fetch-depth'], 0)

    def test_the_nightly_scan_reads_the_full_history_read_only(self):
        doc = _yaml().safe_load(NIGHTLY.read_text(encoding='utf-8'))
        self.assertEqual(set(doc[True]), {'schedule', 'workflow_dispatch'})
        self.assertEqual(len(doc[True]['schedule']), 1)
        self.assertEqual(doc['permissions'], {'contents': 'read'})
        self.assertEqual(list(doc['jobs']), ['secret-scan'])
        job = doc['jobs']['secret-scan']
        self.assertEqual(job['runs-on'], 'ubuntu-26.04')
        self.assertIs(job['steps'][0]['with']['persist-credentials'], False)
        self.assertEqual(job['steps'][0]['with']['fetch-depth'], 0)
        self.assertEqual(job['steps'][-1]['run'].strip(), FULL_SCAN)
        self.assertNotIn('secrets.', NIGHTLY.read_text(encoding='utf-8'))

    def test_no_condition_can_skip_a_scan(self):
        """RVC-4: a job-level `if` on either scan job, an `if` on a nightly step, or a cron that never fires
        would leave a scan unrun with every test green."""
        ci_job = _scan_job(CI)
        self.assertNotIn('if', ci_job)
        conditions = {s.get('name'): s['if'] for s in ci_job['steps'] if 'if' in s}
        self.assertEqual(conditions, {"Scan the pull request's own commits": "github.event_name == 'pull_request'",
                                      'Scan full history': "github.event_name != 'pull_request'"})
        nightly = _scan_job(NIGHTLY)
        self.assertNotIn('if', nightly)
        for step in nightly['steps']:
            self.assertNotIn('if', step, step.get('name'))
        doc = _yaml().safe_load(NIGHTLY.read_text(encoding='utf-8'))
        self.assertEqual(doc[True]['schedule'], [{'cron': NIGHTLY_CRON}])

    def test_the_installer_refuses_a_git_that_cannot_read_a_merge_resolution(self):
        text = INSTALL.read_text(encoding='utf-8')
        self.assertLess(text.index('--version'), text.index('curl '), 'the git check comes before the download')


@unittest.skipIf(os.name == 'nt' or shutil.which('git') is None or shutil.which('bash') is None,
                 'the step is a bash script run against a git history')
class ThePullRequestScan(unittest.TestCase):
    """ci.yml's pull-request step on a real git history: what its range selects (``git log``, which gitleaks
    runs with the same options) and what the step does with a base or head git cannot resolve."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / 'repo'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'test')
        self.commit('root')
        self.base = self.commit('base')

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.repo, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name, parent=None):
        if parent is not None:
            self.git('checkout', '-q', '--detach', parent)
        (self.repo / name).write_text(name, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', name)
        return self.git('rev-parse', 'HEAD')

    def merge(self, ours, theirs):
        self.git('checkout', '-q', '--detach', ours)
        self.git('merge', '-q', '--no-ff', '-m', 'merge', theirs)
        return self.git('rev-parse', 'HEAD')

    def scanned(self, base, head):
        """The commits the step's --log-opts hand to git log for this base and head."""
        opts = re.search(r'--log-opts="([^"]*)"', _pr_step()['run']).group(1)
        opts = opts.replace('${BASE_SHA}', base).replace('${HEAD_SHA}', head)
        return set(self.git('log', '--format=%H', *opts.split()).split())

    def test_a_commit_brought_in_through_a_merge_is_scanned(self):
        own = self.commit('own', parent=self.base)
        other = self.commit('other-branch', parent=self.base)
        head = self.merge(own, other)
        self.assertEqual(self.scanned(self.base, head), {own, other, head})

    def test_the_base_branchs_commits_merged_into_the_pull_request_are_not(self):
        own = self.commit('own', parent=self.base)
        main_later = self.commit('main-later', parent=self.base)
        head = self.merge(own, main_later)
        self.assertEqual(self.scanned(main_later, head), {own, head})

    def _evil_merge(self):
        """A merge whose conflict resolution adds a line neither parent has (RVC-3's shape)."""
        (self.repo / 'f.txt').write_text('base\n', encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'f')
        fork = self.git('rev-parse', 'HEAD')
        ours = self.commit_file('f.txt', 'ours\n', fork)
        theirs = self.commit_file('f.txt', 'theirs\n', fork)
        self.git('checkout', '-q', '--detach', ours)
        subprocess.run(['git', 'merge', '-q', '--no-ff', '-m', 'merge', theirs], cwd=self.repo, capture_output=True)
        (self.repo / 'f.txt').write_text('ours\nRESOLUTION-ONLY-LINE\n', encoding='utf-8')
        self.git('add', 'f.txt')
        self.git('commit', '-q', '--no-edit')
        return fork, self.git('rev-parse', 'HEAD')

    def commit_file(self, name, text, parent):
        self.git('checkout', '-q', '--detach', parent)
        (self.repo / name).write_text(text, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', text.strip())
        return self.git('rev-parse', 'HEAD')

    def test_what_only_a_merge_resolution_adds_is_read_by_the_pull_request_and_the_full_scans(self):
        fork, head = self._evil_merge()
        pr = re.search(r'--log-opts="([^"]*)"', _pr_step()['run']).group(1)
        pr = pr.replace('${BASE_SHA}', fork).replace('${HEAD_SHA}', head)
        full = re.search(r'--log-opts="([^"]*)"', FULL_SCAN).group(1)
        for name, opts in (('pull request', pr), ('full history', full)):
            with self.subTest(scan=name):
                # gitleaks runs `git log -p -U0 <log-opts>` and scans its patch text.
                self.assertIn('+RESOLUTION-ONLY-LINE', self.git('log', '-p', '-U0', *opts.split()))

    def _run_step(self, base, head):
        calls = self.tmp / 'calls'
        stand_in = self.tmp / 'gitleaks'
        stand_in.write_text('#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s"\n' % calls, encoding='utf-8')
        stand_in.chmod(0o755)
        script = self.tmp / 'step.sh'
        script.write_text(_pr_step()['run'].replace('/tmp/gitleaks', str(stand_in)), encoding='utf-8')
        env = dict(os.environ, BASE_SHA=base, HEAD_SHA=head)
        r = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', str(script)], cwd=self.repo,
                           env=env, capture_output=True, text=True, timeout=60)
        return r, (calls.read_text(encoding='utf-8').splitlines() if calls.exists() else [])

    def test_the_step_scans_when_both_ends_resolve(self):
        head = self.commit('own', parent=self.base)
        r, calls = self._run_step(self.base, head)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(calls, ['git --no-banner --redact --log-opts=--diff-merges=remerge %s..%s .'
                                 % (self.base, head)])

    def test_the_step_fails_when_an_end_does_not_resolve(self):
        head = self.commit('own', parent=self.base)
        for base_sha, head_sha in (('1' * 40, head), (self.base, '2' * 40), ('', head), (self.base, '')):
            with self.subTest(base=base_sha[:6], head=head_sha[:6]):
                r, calls = self._run_step(base_sha, head_sha)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('::error::', r.stdout + r.stderr)
                self.assertEqual(calls, [], 'gitleaks must not run: it passes on what git cannot resolve')


@unittest.skipIf(os.name == 'nt' or shutil.which('git') is None or shutil.which('sh') is None,
                 'the hook is a POSIX sh script run by git')
class ThePrePushHook(unittest.TestCase):
    """The real hook against a repository of temp commits, with a stand-in gitleaks."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / 'repo'
        (self.repo / '.github').mkdir(parents=True)
        (self.repo / '.githooks').mkdir()
        shutil.copy(PIN, self.repo / '.github' / 'gitleaks.pin')
        shutil.copy(CONFIG, self.repo / '.gitleaks.toml')
        shutil.copy(HOOK, self.repo / '.githooks' / 'pre-push')
        self.git('init', '-q', '.')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'test')
        self.commit('base')
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        self.calls = self.tmp / 'calls'
        stand_in = self.bin / 'gitleaks'
        stand_in.write_text(
            '#!/bin/sh\n'
            'if [ "$1" = version ]; then echo "%s"; exit 0; fi\n'
            'printf "%%s\\n" "$*" >> "%s"\n'
            'if [ -f "%s" ]; then case "$*" in *"$(cat "%s")"*) exit 1 ;; esac; fi\n'
            'exit 0\n' % (_pin()['VERSION'], self.calls, self.tmp / 'leak', self.tmp / 'leak'), encoding='utf-8')
        stand_in.chmod(0o755)

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.repo, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name):
        (self.repo / name).write_text(name, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', name)
        return self.git('rev-parse', 'HEAD')

    def push(self, lines, leak=False):
        """`leak`: True for a finding in every scan, or a sha whose scan alone finds one."""
        if leak:
            (self.tmp / 'leak').write_text('' if leak is True else leak, encoding='utf-8')
        env = dict(os.environ, PATH='%s%s%s' % (self.bin, os.pathsep, os.environ['PATH']))
        r = subprocess.run(['sh', str(self.repo / '.githooks' / 'pre-push'), 'origin', 'url'], cwd=self.repo,
                           input=''.join('%s\n' % ln for ln in lines), env=env, capture_output=True, text=True)
        calls = self.calls.read_text(encoding='utf-8').splitlines() if self.calls.exists() else []
        return r, calls

    def test_an_update_scans_exactly_the_new_commits(self):
        old = self.git('rev-parse', 'HEAD')
        new = self.commit('second')
        r, calls = self.push(['refs/heads/main %s refs/heads/main %s' % (new, old)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(calls), 1)
        self.assertIn('--log-opts --diff-merges=remerge %s..%s ' % (old, new), calls[0] + ' ')
        self.assertIn('--config %s ' % (self.repo / '.gitleaks.toml'), calls[0])

    def test_a_new_ref_scans_what_no_remote_ref_holds(self):
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['refs/heads/x %s refs/heads/x %s' % (head, ZERO)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('--log-opts --diff-merges=remerge %s --not --remotes=origin ' % head, calls[0] + ' ')

    def test_a_remote_tip_this_clone_never_saw_is_scanned_like_a_new_ref(self):
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['refs/heads/main %s refs/heads/main %s' % (head, '1' * 40)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('--log-opts --diff-merges=remerge %s --not --remotes=origin ' % head, calls[0] + ' ')

    def test_a_finding_refuses_the_push(self):
        old = self.git('rev-parse', 'HEAD')
        new = self.commit('second')
        r, _ = self.push(['refs/heads/main %s refs/heads/main %s' % (new, old)], leak=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn('the push is refused', r.stderr)

    def test_every_ref_of_a_push_is_scanned_a_finding_in_the_last_refuses(self):
        clean = self.git('rev-parse', 'HEAD')
        leaking = self.commit('second')
        r, calls = self.push(['refs/heads/a %s refs/heads/a %s' % (clean, ZERO),
                              'refs/heads/b %s refs/heads/b %s' % (leaking, ZERO)], leak=leaking)
        self.assertEqual(r.returncode, 1, 'a finding in the second ref of a push was let through')
        self.assertIn('the push is refused', r.stderr)
        self.assertEqual(len(calls), 2)
        self.assertIn(' %s --not ' % clean, ' ' + calls[0])
        self.assertIn(' %s --not ' % leaking, ' ' + calls[1])

    def _with_git_version(self, version):
        real = shutil.which('git')
        fake = self.bin / 'git'
        fake.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo "%s"; exit 0; fi\nexec "%s" "$@"\n'
                        % (version, real), encoding='utf-8')
        fake.chmod(0o755)

    def test_a_git_that_cannot_read_a_merge_resolution_is_refused(self):
        head = self.git('rev-parse', 'HEAD')
        for version in ('git version 2.35.8', 'git version 2.35.1.windows.2', 'git version 1.99.0', 'hub 2.14'):
            with self.subTest(version=version):
                self._with_git_version(version)
                r, calls = self.push(['refs/heads/x %s refs/heads/x %s' % (head, ZERO)])
                self.assertEqual(r.returncode, 1)
                self.assertIn('2.36', r.stderr)
                self.assertIn('the push is refused', r.stderr)
                self.assertEqual(calls, [], 'never scanned around')

    def test_a_git_from_2_36_on_scans(self):
        head = self.git('rev-parse', 'HEAD')
        for version in ('git version 2.36.0', 'git version 2.39.5 (Apple Git-154)', 'git version 2.47.1.windows.1',
                        'git version 3.0.0'):
            with self.subTest(version=version):
                self._with_git_version(version)
                if self.calls.exists():
                    self.calls.unlink()
                r, calls = self.push(['refs/heads/x %s refs/heads/x %s' % (head, ZERO)])
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(len(calls), 1)

    def test_a_deleted_ref_scans_nothing(self):
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['(delete) %s refs/heads/old %s' % (ZERO, head)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, [])

    def test_a_missing_pin_refuses(self):
        (self.repo / '.github' / 'gitleaks.pin').unlink()
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['refs/heads/x %s refs/heads/x %s' % (head, ZERO)])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(calls, [])

    def test_a_gitleaks_of_another_version_is_never_used(self):
        """It is replaced by the pinned download, whose sha256 the hook checks first: the hook
        text holds the asset URL and the check, and never runs a binary it did not verify."""
        text = HOOK.read_text(encoding='utf-8')
        self.assertIn('[ "$(gitleaks version 2>/dev/null)" = "$version" ]', text)
        self.assertIn('releases/download/v$version/gitleaks_${version}_$asset.$ext', text)
        self.assertLess(text.index('if [ "$got" != "$want" ]'), text.index('tar -C "$cache" -xzf'))


@unittest.skipIf(os.name == 'nt' or shutil.which('git') is None or shutil.which('sh') is None
                 or shutil.which('tar') is None, 'the hook is a POSIX sh script run by git')
class TheHookRunsOnlyAVerifiedDownload(unittest.TestCase):
    """The hook's download path, run for real: no gitleaks on PATH, a stand-in `curl` that
    serves a well-formed release archive holding a `gitleaks` which records that it ran. The
    archive's sha256 is not the pinned one, so the hook must refuse before unpacking it; with a
    pin naming that archive's sha256 the same archive is unpacked and run (VC-6)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / 'repo'
        (self.repo / '.github').mkdir(parents=True)
        (self.repo / '.githooks').mkdir()
        shutil.copy(PIN, self.repo / '.github' / 'gitleaks.pin')
        shutil.copy(CONFIG, self.repo / '.gitleaks.toml')
        shutil.copy(HOOK, self.repo / '.githooks' / 'pre-push')
        for args in (('init', '-q', '.'), ('config', 'user.email', 'test@example.invalid'),
                     ('config', 'user.name', 'test'), ('commit', '-q', '--allow-empty', '-m', 'base')):
            subprocess.run(['git', *args], cwd=self.repo, check=True, capture_output=True)
        self.head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=self.repo, check=True, capture_output=True,
                                   text=True).stdout.strip()
        self.ran = self.tmp / 'ran'
        payload = self.tmp / 'gitleaks'
        payload.write_text('#!/bin/sh\necho ran >> "%s"\nexit 0\n' % self.ran, encoding='utf-8')
        payload.chmod(0o755)
        self.archive = self.tmp / 'release.tar.gz'
        with tarfile.open(self.archive, 'w:gz') as tar:
            tar.add(payload, arcname='gitleaks')
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()

    def _curl(self, exit_code=0):
        self.downloads = self.tmp / 'downloads'
        curl = self.bin / 'curl'
        curl.write_text('#!/bin/sh\n'
                        'echo "$*" >> "%s"\n'
                        '[ %d -eq 0 ] || exit %d\n'
                        'while [ $# -gt 0 ]; do\n'
                        '  if [ "$1" = -o ]; then cp "%s" "$2"; fi\n'
                        '  shift\n'
                        'done\n' % (self.downloads, exit_code, exit_code, self.archive), encoding='utf-8')
        curl.chmod(0o755)

    def _pin_the_archive(self, version=None):
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        lines = ['VERSION=%s' % (version or _pin()['VERSION'])] + ['SHA256_%s=%s' % (a, digest) for a in ASSETS]
        (self.repo / '.github' / 'gitleaks.pin').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def _push(self):
        # PATH without any real gitleaks: the stand-in curl, then the system's own tools.
        env = dict(os.environ, PATH=os.pathsep.join((str(self.bin), '/usr/bin', '/bin')))
        return subprocess.run(['sh', str(self.repo / '.githooks' / 'pre-push'), 'origin', 'url'], cwd=self.repo,
                              input='refs/heads/x %s refs/heads/x %s\n' % (self.head, ZERO), env=env,
                              capture_output=True, text=True, timeout=120)

    def _cached_binaries(self):
        return sorted(p.name for p in (self.repo / '.git' / 'gitleaks').glob('*/gitleaks*'))

    def _downloads(self):
        return self.downloads.read_text(encoding='utf-8').splitlines() if self.downloads.exists() else []

    def test_a_download_whose_sha256_is_not_pinned_is_never_unpacked_or_run(self):
        self._curl()
        r = self._push()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('not the pinned', r.stderr)
        self.assertIn('the push is refused', r.stderr)
        self.assertFalse(self.ran.exists(), 'the unverified binary ran')
        self.assertEqual(self._cached_binaries(), [])

    def test_a_failed_download_refuses_the_push(self):
        self._curl(exit_code=22)
        r = self._push()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('could not download gitleaks', r.stderr)
        self.assertIn('the push is refused', r.stderr)
        self.assertFalse(self.ran.exists())
        self.assertEqual(self._cached_binaries(), [])

    def test_a_download_the_pin_names_is_unpacked_and_run(self):
        self._curl()
        self._pin_the_archive()
        r = self._push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.ran.read_text(encoding='utf-8'), 'ran\n')
        self.assertEqual(self._cached_binaries(), ['gitleaks'])

    def test_a_gitleaks_on_path_of_another_version_is_never_run(self):
        """Only asked for its version; the pinned download runs instead."""
        asked = self.tmp / 'asked'
        other = self.bin / 'gitleaks'
        other.write_text('#!/bin/sh\necho "$*" >> "%s"\n[ "$1" = version ] && echo 8.27.0\nexit 0\n' % asked,
                         encoding='utf-8')
        other.chmod(0o755)
        self._curl()
        self._pin_the_archive()
        r = self._push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(asked.read_text(encoding='utf-8').splitlines(), ['version'])
        self.assertEqual(self.ran.read_text(encoding='utf-8'), 'ran\n')
        self.assertEqual(len(self._downloads()), 1)

    def test_a_moved_pin_downloads_its_own_version_into_its_own_cache(self):
        self._curl()
        for version in ('8.28.0', '8.29.9'):
            self._pin_the_archive(version)
            r = self._push()
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self._downloads()), 2, 'the second pin reused the first version\'s binary')
        self.assertIn('/v8.29.9/gitleaks_8.29.9_', self._downloads()[1])
        caches = sorted(p.parent.name for p in (self.repo / '.git' / 'gitleaks').glob('*/gitleaks*'))
        self.assertEqual([c.split('-', 1)[0] for c in caches], ['8.28.0', '8.29.9'])


@unittest.skipIf(os.name == 'nt' or shutil.which('bash') is None, 'the installer is a bash script')
class TheInstallerChecksGit(unittest.TestCase):
    """`install_gitleaks.sh` refuses a git older than 2.36 before it downloads anything: the scans read merge
    resolutions with `--diff-merges=remerge`, and gitleaks passes on git's error (RVC-3)."""

    def _run(self, version):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / '.github').mkdir()
        shutil.copy(PIN, tmp / '.github' / 'gitleaks.pin')
        bin_dir = tmp / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'git').write_text('#!/bin/sh\necho "%s"\n' % version, encoding='utf-8')
        (bin_dir / 'curl').write_text('#!/bin/sh\necho curl >> "%s"\nexit 22\n' % (tmp / 'curl.log'),
                                      encoding='utf-8')
        for tool in ('git', 'curl'):
            (bin_dir / tool).chmod(0o755)
        r = subprocess.run(['bash', str(INSTALL)], cwd=tmp, capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PATH=os.pathsep.join((str(bin_dir), '/usr/bin', '/bin'))))
        return r, (tmp / 'curl.log').exists()

    def test_an_old_git_is_refused_before_the_download(self):
        for version in ('git version 2.35.8', 'git version 2.34.1', 'nothing'):
            with self.subTest(version=version):
                r, downloaded = self._run(version)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('::error::', r.stdout + r.stderr)
                self.assertIn('2.36', r.stdout + r.stderr)
                self.assertFalse(downloaded)

    def test_a_git_from_2_36_on_goes_on_to_the_download(self):
        for version in ('git version 2.36.0', 'git version 2.43.0', 'git version 2.53.0'):
            with self.subTest(version=version):
                _r, downloaded = self._run(version)
                self.assertTrue(downloaded)


class TheSelfTestFakes(unittest.TestCase):
    def test_they_are_fixed_and_each_starts_where_the_rule_can_match(self):
        """Deterministic (no draw), and none starts with `+` or `/`, which generic-api-key cannot match."""
        self.assertEqual(_self_test_fakes(), _self_test_fakes())
        for label, (_key, value) in _self_test_fakes().items():
            with self.subTest(fake=label):
                self.assertRegex(value[0], r'[A-Za-z0-9]')
        source = Path(__file__).read_text(encoding='utf-8')
        real = source[source.index('\nclass TheRealBinary('):]
        self.assertNotIn('secrets.', real, 'the self-test draws nothing at random')


class TheIgnoreFile(unittest.TestCase):
    def test_every_fingerprint_sits_under_a_uniquely_numbered_comment(self):
        numbers, current, problems = [], None, []
        for i, line in enumerate(IGNORE.read_text(encoding='utf-8').splitlines(), 1):
            m = re.match(r'^# (\d+)\. ', line)
            if m:
                current = int(m.group(1))
                numbers.append(current)
            elif line and not line.startswith('#'):
                if not re.match(r'^[0-9a-f]{40}:[^:]+:[a-z0-9-]+:\d+$', line):
                    problems.append((i, 'not a fingerprint'))
                if current is None:
                    problems.append((i, 'no numbered comment above it'))
        self.assertEqual(problems, [])
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)), 'numbered 1..n, each once, in order')


def _real_gitleaks():
    want = _pin()['VERSION']
    for cand in (os.environ.get('EDUBOTICS_GITLEAKS'), shutil.which('gitleaks')):
        if cand and Path(cand).exists():
            try:
                got = subprocess.run([cand, 'version'], capture_output=True, text=True, timeout=30).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                continue
            if got == want:
                return cand
    return None


class TheRealBinary(unittest.TestCase):
    def setUp(self):
        self.gitleaks = _real_gitleaks()
        if not self.gitleaks:
            if os.environ.get('EDUBOTICS_REQUIRE_GITLEAKS') == '1':
                self.fail('EDUBOTICS_REQUIRE_GITLEAKS=1 and no gitleaks of the pinned version here')
            self.skipTest('the pinned gitleaks is not here (EDUBOTICS_GITLEAKS)')
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)

    def scan(self, text):
        (self.tmp / 'sample.py').write_text(text, encoding='utf-8')
        r = subprocess.run([self.gitleaks, 'dir', '--no-banner', '--redact', '--config', str(CONFIG),
                            '--exit-code', '9', str(self.tmp / 'sample.py')], capture_output=True, text=True,
                           timeout=120)
        self.assertIn(r.returncode, (0, 9), r.stderr)
        return r.returncode == 9

    def test_the_benign_values_pass(self):
        for value in BENIGN:
            with self.subTest(value=value[:6]):
                self.assertFalse(self.scan('websocket_key = "%s"\n' % value))

    def test_a_fake_of_the_same_class_and_a_provider_token_are_found(self):
        for label, (key, value) in _self_test_fakes().items():
            with self.subTest(fake=label):
                self.assertTrue(self.scan('%s = "%s"\n' % (key, value)))


if __name__ == '__main__':
    unittest.main()
