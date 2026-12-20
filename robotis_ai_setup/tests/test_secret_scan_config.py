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
- `.github/gitleaks.pin` is the one version and the sha256 of each release asset;
  ci.yml's secret-scan runs the same version and linux_x64 digest.
- `.githooks/pre-push` reads that pin and refuses a push whose commits gitleaks flags:
  driven here with a stand-in gitleaks on PATH (it reports the pinned version and
  records the range it was asked to scan), so the range rules hold on every platform;
  and with no gitleaks on PATH, through its download path with a stand-in `curl`: a
  download whose sha256 the pin does not name is never unpacked or run, a failed
  download refuses, a pinned one is unpacked and run.
- `.gitleaksignore`: every fingerprint line sits under a comment block numbered
  uniquely, in order.

With the pinned binary available (`EDUBOTICS_GITLEAKS`, or a `gitleaks` on PATH that
reports the pinned version) `TheRealBinary` scans temp files; without it the class skips
(it is never a CI gate: no CI job installs it beside these tests).
"""
import base64
import hashlib
import os
import re
import secrets
import shutil
import string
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

    def test_ci_runs_the_pinned_version_and_linux_digest(self):
        text = CI.read_text(encoding='utf-8')
        job = text[text.index('\n  secret-scan:'):]
        job = job[:job.index('\n  react-lint:')]
        pin = _pin()
        self.assertEqual(re.findall(r'^\s+VERSION=(\S+)$', job, re.M), [pin['VERSION']])
        self.assertEqual(re.findall(r'^\s+SHA256=(\S+)$', job, re.M), [pin['SHA256_linux_x64']])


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
        self.assertIn('--log-opts %s..%s ' % (old, new), calls[0] + ' ')
        self.assertIn('--config %s ' % (self.repo / '.gitleaks.toml'), calls[0])

    def test_a_new_ref_scans_what_no_remote_ref_holds(self):
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['refs/heads/x %s refs/heads/x %s' % (head, ZERO)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('--log-opts %s --not --remotes=origin ' % head, calls[0] + ' ')

    def test_a_remote_tip_this_clone_never_saw_is_scanned_like_a_new_ref(self):
        head = self.git('rev-parse', 'HEAD')
        r, calls = self.push(['refs/heads/main %s refs/heads/main %s' % (head, '1' * 40)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('--log-opts %s --not --remotes=origin ' % head, calls[0] + ' ')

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
            self.skipTest('the pinned gitleaks is not here (EDUBOTICS_GITLEAKS); never a CI gate')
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
        fake = base64.b64encode(secrets.token_bytes(30)).decode('ascii')
        self.assertTrue(self.scan('api_key = "%s"\n' % fake))
        token = 'ghp_' + ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        self.assertTrue(self.scan('GITHUB_TOKEN = "%s"\n' % token))


if __name__ == '__main__':
    unittest.main()
