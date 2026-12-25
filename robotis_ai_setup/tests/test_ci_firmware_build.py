# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml builds the HAT (A) firmware for real when the firmware, the protocol or the simulated arm changes (owner Q8,
2026-12-15).

Until then nobody but one Mac had run the ESP-IDF compile, the resolved-config check and the QEMU vectors; a
Kconfig dependency that drops an option, a toolchain-only error or a non-reproducible image would first show at the
owner's flash (E2E-11). The job ``firmware-build`` runs ``native/firmware/hat_a/build.sh`` for the ``bench`` variant
with a throwaway key and the reproducibility, key and QEMU checks, gated on a change under ``native/firmware/``,
``native/protocol/`` or ``native/devboard/`` (the arm on the bus of ``--qemu-board``). This holds:

- the job exists, names a pinned runner and a timeout, checks out without credentials and with the history, asks
  for no permission of its own and carries no ``continue-on-error`` anywhere;
- its ``decide`` step (``.github/scripts/changed_under.sh``, which ``whole-chain`` calls as well), run with bash against a real git
  history (``TheDecision``, as native-proof's ``changes`` job is run), builds exactly when a pull request's merge base or a push's ``before`` shows a change under those
  paths — however large the diff (a ``grep -q`` behind a pipe SIGPIPEd ``git diff`` under ``pipefail``
  and read a firmware change as none, RVC-1), a file moved out of a folder or deleted from it included — and
  builds whenever it has no base to diff against or git fails; its inputs are exactly the event's own SHAs, and
  neither the job nor the step carries an ``if``; the disk step, the build and the manifest are gated on its
  answer, exactly, and the build step is the one command, nothing after it (RVC-4);
- the build is the bench variant with ``--scratch-key``, ``--check-repro``, ``--check-key`` and ``--qemu-vectors``,
  never ``--bench-key`` or a release key, and nothing in the job names a secret, a token or the signing script
  (owner Q-B3: the keys stay offline);
- the step after it builds the prod variant, the one that ships, and runs that image under QEMU with a simulated arm
  (``--qemu-board``: the only place in CI where the HAL's two tasks, ``hal_bus.c`` and ``hal_link.c``, run), with a
  bound of its own; both manifests go into the run summary;
- ``build.sh`` builds in an image pinned by digest, and no longer says it never runs in CI;
- ci.yml's concurrency group cancels an older run of the same pull request only: two pushes to a branch never
  share a group, so no push goes unjudged (``TheConcurrency``, RV2C-4).
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
CI = REPO / '.github' / 'workflows' / 'ci.yml'
BUILD_SH = REPO / 'native' / 'firmware' / 'hat_a' / 'build.sh'
JOB = 'firmware-build'
CHECKS = ('--check-repro', '--check-key', '--qemu-vectors')
BENCH = 'bash native/firmware/hat_a/build.sh --variant bench --scratch-key --check-repro --check-key --qemu-vectors'
QEMU_BOARD = 'bash native/firmware/hat_a/build.sh --variant prod --scratch-key --qemu-board'


def _job(name=JOB):
    return yaml.safe_load(CI.read_text(encoding='utf-8'))['jobs'][name]


def _job_text():
    text = CI.read_text(encoding='utf-8')
    start = text.index('\n  %s:\n' % JOB)
    nxt = re.search(r'^  [a-z][a-z0-9-]*:\n', text[start + 2:], re.M)
    return text[start:start + 2 + nxt.start()]


class TheFirmwareBuildJob(unittest.TestCase):
    def test_it_exists_on_a_pinned_runner_with_a_timeout_and_no_credentials(self):
        job = _job()
        self.assertEqual(job['runs-on'], 'ubuntu-26.04')
        self.assertGreaterEqual(job['timeout-minutes'], 60)
        checkout = job['steps'][0]
        self.assertTrue(checkout['uses'].startswith('actions/checkout@'))
        self.assertIs(checkout['with']['persist-credentials'], False)
        self.assertEqual(checkout['with']['fetch-depth'], 0)

    def test_it_never_fails_open(self):
        job = _job()
        self.assertNotIn('permissions', job, "the workflow's read-only token, nothing more")
        self.assertNotIn('continue-on-error', job)
        for step in job['steps']:
            with self.subTest(step=step.get('name')):
                self.assertNotIn('continue-on-error', step)

    def test_the_job_and_its_decision_run_on_every_event(self):
        job = _job()
        self.assertNotIn('if', job, 'a job-level condition skips the decision itself')
        (decide,) = [s for s in job['steps'] if s.get('id') == 'decide']
        self.assertNotIn('if', decide)
        self.assertEqual(decide['env'], {
            'EVENT_NAME': '${{ github.event_name }}',
            'HEAD_SHA': '${{ github.sha }}',
            'BASE_SHA': '${{ github.event.pull_request.base.sha }}',
            'BEFORE_SHA': '${{ github.event.before }}',
        })

    def test_the_two_build_steps_are_one_command_each(self):
        builds = [s for s in _job()['steps'] if 'build.sh' in s.get('run', '')]
        self.assertEqual([s['run'].strip() for s in builds], [BENCH, QEMU_BOARD])
        for step in builds:
            self.assertNotIn('shell', step)

    def test_the_image_under_qemu_has_a_bound_of_its_own(self):
        job = _job()
        (step,) = [s for s in job['steps'] if '--qemu-board' in s.get('run', '')]
        self.assertGreaterEqual(step['timeout-minutes'], 20)
        self.assertGreaterEqual(job['timeout-minutes'], step['timeout-minutes'] + 40, 'the rest of the job keeps its room')

    def test_every_step_after_the_decision_is_gated_on_it_exactly(self):
        steps = _job()['steps']
        self.assertEqual([s.get('id') for s in steps[:2]], [None, 'decide'])
        want = ["steps.decide.outputs.build == 'true'"] * 3 + ["always() && steps.decide.outputs.build == 'true'"]
        self.assertEqual([s.get('if') for s in steps[2:-1]], want)
        self.assertIn('bound_notice.py', steps[-1]['run'])   # test_ci_time_bounds.py holds it
        self.assertIn('free-disk-space', steps[2]['uses'])
        self.assertIn('build.sh', steps[3]['run'])
        self.assertIn('--qemu-board', steps[4]['run'])
        self.assertIn('BUILD-MANIFEST.json', steps[-2]['run'])
        for variant in ('bench', 'prod'):
            self.assertRegex(steps[-2]['run'], r'for variant in [a-z ]*\b%s\b' % variant)

    def test_the_build_is_the_bench_variant_with_a_throwaway_key_and_every_check(self):
        build = next(s['run'] for s in _job()['steps'] if 'build.sh' in s.get('run', ''))
        words = build.split()
        self.assertEqual(words[:2], ['bash', 'native/firmware/hat_a/build.sh'])
        self.assertEqual(words[words.index('--variant') + 1], 'bench')
        self.assertIn('--scratch-key', words)
        for check in CHECKS:
            self.assertIn(check, words)
        self.assertNotIn('--bench-key', words)

    def test_no_secret_no_token_no_signing(self):
        text = _job_text()
        for forbidden in ('secrets.', 'GITHUB_TOKEN', 'sign_release', 'release_pub.pem', 'PRIVATE', 'password'):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, text)


class TheDecision(unittest.TestCase):
    """The ``decide`` step's own command, run with bash against a real git history. ``test_ci_whole_chain.py`` asks the same of its
    job."""

    job = JOB
    starts_it = ('native/firmware/hat_a/main.c', 'native/firmware/core/x.h', 'native/protocol/vectors/x.json',
                 'native/devboard/edubotics_devboard/feetech_sim.py')
    starts_nothing = ('docs/x.md', 'native/engine/x.py', 'native/firmwarex/x.c', 'nativex/firmware/x.c', '.github/workflows/ci.yml',
                      'x/native/firmware/y.c')

    @classmethod
    def setUpClass(cls):
        if shutil.which('bash') is None or shutil.which('git') is None:
            raise unittest.SkipTest('bash and git are needed')
        cls.tmp = tempfile.mkdtemp(prefix='firmware-build-decide-')
        cls.script = Path(cls.tmp) / 'decide.sh'
        job = _job(cls.job)
        (step,) = [s for s in job['steps'] if s.get('id') == 'decide']
        cls.script.write_text(step['run'], encoding='utf-8')
        cls.env, cls.of_the_job = step['env'], job.get('env', {})
        cls.repo = Path(cls.tmp) / 'repo'
        cls.repo.mkdir()
        cls._git('init', '-q', '-b', 'main')
        cls._git('config', 'user.email', 'ci@example.invalid')
        cls._git('config', 'user.name', 'ci')
        script = '.github/scripts/changed_under.sh'
        cls.base = cls._commit({'README.md': 'base\n', 'native/firmware/hat_a/main.c': 'int x;\n',
                                script: (REPO / script).read_text(encoding='utf-8')})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _git(cls, *args):
        return subprocess.run(['git', '-C', str(cls.repo), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    @classmethod
    def _commit(cls, files, parent=None):
        if parent is not None:
            cls._git('checkout', '-q', '--detach', parent)
        for rel, text in files.items():
            path = cls.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        cls._git('add', '-A')
        cls._git('commit', '-q', '-m', 'x')
        return cls._git('rev-parse', 'HEAD')

    def _decide(self, event, head, base_sha='', before=''):
        self.assertEqual(sorted(self.env), ['BASE_SHA', 'BEFORE_SHA', 'EVENT_NAME', 'HEAD_SHA'])
        out = Path(self.tmp) / 'out.txt'
        out.write_text('', encoding='utf-8')
        env = {**self.of_the_job, 'PATH': os.environ['PATH'], 'GITHUB_OUTPUT': str(out), 'EVENT_NAME': event, 'HEAD_SHA': head,
               'BASE_SHA': base_sha, 'BEFORE_SHA': before}
        # GitHub's default shell for a run step on Linux.
        result = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', str(self.script)],
                                cwd=self.repo, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = out.read_text(encoding='utf-8').split()
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def _pr(self, files):
        return self._decide('pull_request', self._commit(files, parent=self.base), base_sha=self.base)

    def test_a_pull_request_touching_what_the_job_runs_builds(self):
        for path in self.starts_it:
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: 'changed\n'}), 'build=true')

    def test_a_pull_request_touching_anything_else_does_not(self):
        for path in self.starts_nothing:
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: 'changed\n'}), 'build=false')

    def test_a_large_pull_request_touching_the_firmware_builds_wherever_the_path_sorts(self):
        """6000 other paths: the diff's text is far beyond a pipe's buffer (RVC-1: from about 900 paths a
        firmware change read as none), the firmware path first in sorted order, then last."""
        many = {'zz/f%04d.txt' % i: '%d\n' % i for i in range(6000)}
        self.assertEqual(self._pr({**many, 'native/firmware/hat_a/main.c': 'big\n'}), 'build=true')
        early = {'aa/f%04d.txt' % i: '%d\n' % i for i in range(6000)}
        self.assertEqual(self._pr({**early, 'native/protocol/vectors/z.json': 'big\n'}), 'build=true')
        self.assertEqual(self._pr({**early, 'docs/x.md': 'big\n'}), 'build=false')

    def test_a_file_moved_out_of_or_deleted_from_the_folders_builds(self):
        moved = self._commit({'native/protocol/vectors/m.json': '{"vector": 1}\n' * 20}, parent=self.base)
        (self.repo / 'native' / 'tests').mkdir(parents=True, exist_ok=True)
        self._git('mv', 'native/protocol/vectors/m.json', 'native/tests/m.json')
        self._git('commit', '-q', '-m', 'move')
        self.assertEqual(self._decide('pull_request', self._git('rev-parse', 'HEAD'), base_sha=moved), 'build=true')
        self._git('checkout', '-q', '--detach', self.base)
        self._git('rm', '-q', 'native/firmware/hat_a/main.c')
        self._git('commit', '-q', '-m', 'delete')
        self.assertEqual(self._decide('pull_request', self._git('rev-parse', 'HEAD'), base_sha=self.base),
                         'build=true')

    def test_a_git_failure_builds(self):
        """A diff git cannot answer (a corrupt object, a missing tree) must not read as no change."""
        head = self._commit({'docs/x.md': 'doc\n'}, parent=self.base)
        tree = self._git('rev-parse', head + '^{tree}')
        obj = self.repo / '.git' / 'objects' / tree[:2] / tree[2:]
        saved = obj.read_bytes()
        obj.chmod(0o644)
        obj.write_bytes(b'broken')
        try:
            self.assertEqual(self._decide('push', head, before=self.base), 'build=true')
        finally:
            obj.write_bytes(saved)

    def test_a_pull_request_is_judged_by_its_merge_base_not_by_main_moving_on(self):
        branch = self._commit({'docs/x.md': 'doc\n'}, parent=self.base)
        main_later = self._commit({'native/protocol/y.json': '1\n'}, parent=self.base)
        self.assertEqual(self._decide('pull_request', branch, base_sha=main_later), 'build=false')

    def test_a_pull_request_whose_base_cannot_be_resolved_builds(self):
        head = self._commit({'docs/x.md': 'doc\n'}, parent=self.base)
        self.assertEqual(self._decide('pull_request', head, base_sha='1' * 40), 'build=true')
        self.assertEqual(self._decide('pull_request', head, base_sha=''), 'build=true')

    def test_a_push_is_judged_against_before(self):
        docs = self._commit({'docs/x.md': 'doc\n'}, parent=self.base)
        self.assertEqual(self._decide('push', docs, before=self.base), 'build=false')
        firmware = self._commit({'native/firmware/hat_a/main.c': 'int y;\n'}, parent=docs)
        self.assertEqual(self._decide('push', firmware, before=docs), 'build=true')

    def test_a_push_of_several_commits_is_judged_from_before_not_from_its_last_commit(self):
        """A push carries every commit since ``before``: the firmware in an earlier one builds even when the
        last one touches only the docs (RV2C-2: judged against ``HEAD^`` it would read as no change)."""
        firmware = self._commit({'native/firmware/hat_a/main.c': 'int z;\n'}, parent=self.base)
        docs = self._commit({'docs/x.md': 'later\n'}, parent=firmware)
        self.assertEqual(self._decide('push', docs, before=self.base), 'build=true')

    def test_a_push_with_no_usable_before_builds(self):
        head = self._commit({'docs/x.md': 'doc\n'}, parent=self.base)
        for before in ('0' * 40, '', '2' * 40):
            with self.subTest(before=before):
                self.assertEqual(self._decide('push', head, before=before), 'build=true')


class TheConcurrency(unittest.TestCase):
    """ci.yml's group cancels an older run of the same pull request only. Every other run (a push to
    ``main`` or a ``release/**`` branch, a dispatch) has a group of its own (``github.run_id``): a newer
    push never cancels the running one, so every push is judged and a firmware change in a cancelled
    push is not skipped for good (the next push's ``before`` is the cancelled one's head; RV2C-4)."""

    @staticmethod
    def _group(context):
        expr = yaml.safe_load(CI.read_text(encoding='utf-8'))['concurrency']['group']
        names = {'workflow': 'CI', 'event.pull_request.number': None, 'ref': 'refs/heads/main', 'run_id': 1}
        names.update(context)

        def value(m):
            options = [o.strip() for o in m.group(1).split('||')]
            for option in options:
                got = names[option[len('github.'):]]
                if got:
                    return str(got)
            return ''
        return re.sub(r'\$\{\{\s*(.*?)\s*\}\}', value, expr)

    def test_two_pushes_to_a_branch_never_share_a_group(self):
        for ref in ('refs/heads/main', 'refs/heads/release/2.41'):
            with self.subTest(ref=ref):
                self.assertNotEqual(self._group({'ref': ref, 'run_id': 101}), self._group({'ref': ref, 'run_id': 102}))

    def test_two_runs_of_one_pull_request_share_a_group_and_the_newer_cancels(self):
        pr = {'event.pull_request.number': 167, 'ref': 'refs/pull/167/merge'}
        self.assertEqual(self._group({**pr, 'run_id': 101}), self._group({**pr, 'run_id': 102}))
        self.assertNotEqual(self._group({**pr, 'run_id': 101}),
                            self._group({'event.pull_request.number': 168, 'ref': 'refs/pull/168/merge'}))
        self.assertIs(yaml.safe_load(CI.read_text(encoding='utf-8'))['concurrency']['cancel-in-progress'], True)


class TheBuildScript(unittest.TestCase):
    def test_it_builds_in_an_image_pinned_by_digest(self):
        self.assertRegex(BUILD_SH.read_text(encoding='utf-8'),
                         r'(?m)^IMAGE_REF="espressif/idf@sha256:[0-9a-f]{64}"$')

    def test_it_no_longer_says_it_never_runs_in_ci(self):
        head = BUILD_SH.read_text(encoding='utf-8').split('set -euo pipefail', 1)[0]
        self.assertNotIn('never in CI', head)
        self.assertIn('ci.yml', head)


if __name__ == '__main__':
    unittest.main()
