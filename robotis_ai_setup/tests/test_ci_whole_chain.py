# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml's job ``whole-chain``: the app's own processes against the board's real firmware image
(``native/tests/test_whole_chain.py``).

It is worth something only where it runs for everything it runs. As the last step of ``firmware-build`` it started for 59 of the 279
modules it loads: a change of the node's motion code merged green, and the next pull request of the firmware would have been red
for it (independent check, 2026-12-25). So its paths are whole folders, and two things hold them: here the rig, by its imports; in the
job itself, after the run, what Python really loaded (``.github/scripts/loaded_modules.py``)."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_ci_firmware_build as firmware  # noqa: E402

REPO, JOB = firmware.REPO, 'whole-chain'
BUILD = 'bash native/firmware/hat_a/build.sh --variant prod --scratch-key --flash-images'
CHECK = REPO / '.github' / 'scripts' / 'loaded_modules.py'


def _paths():
    return firmware._job(JOB)['env']['CHAIN_PATHS'].split()


class TheJob(unittest.TestCase):
    def test_it_never_fails_open(self):
        job = firmware._job(JOB)
        self.assertEqual((job['runs-on'], job.get('if'), job.get('permissions'), job.get('continue-on-error')), ('ubuntu-26.04', None, None, None))
        checkout, decide, *rest = job['steps']
        self.assertTrue(checkout['uses'].startswith('actions/checkout@'))
        self.assertEqual(checkout['with'], {'persist-credentials': False, 'fetch-depth': 0})
        theirs = firmware._job()['steps'][1]
        self.assertEqual((decide['id'], decide.get('if'), decide['env']), ('decide', None, theirs['env']))
        self.assertEqual(decide['run'], 'bash .github/scripts/changed_under.sh $CHAIN_PATHS')
        for step in rest:
            with self.subTest(step=step.get('name')):
                self.assertEqual(step['if'], "steps.decide.outputs.build == 'true'")
                self.assertNotIn('continue-on-error', step)

    def test_the_app_meets_this_commit_s_image_on_the_native_proof_s_own_stack(self):
        build, pin, python, install, chain, loaded = firmware._job(JOB)['steps'][2:]
        self.assertEqual(build['run'], BUILD)
        proof = yaml.safe_load((REPO / '.github' / 'workflows' / 'native-proof.yml').read_text(encoding='utf-8'))
        theirs = proof['jobs']['native-linux']['steps']
        self.assertEqual(pin['run'], next(s['run'] for s in theirs if s.get('id') == 'pin'))
        self.assertEqual((python['uses'], python['with']),
                         next((s['uses'], s['with']) for s in theirs if 'setup-python' in s.get('uses', '')))
        lines = [line for line in next(s['run'] for s in theirs if 'native-stack' in s.get('run', '')).splitlines()
                 if not line.startswith('#')]
        self.assertEqual(install['run'].splitlines(), lines, 'the same locks, by the same command')
        self.assertEqual(chain['env'], {'EDUBOTICS_FIRMWARE_IMAGES': '1'})
        self.assertRegex(chain['run'], r'^"\$RUNNER_TEMP/native-stack/bin/python" -m pytest native/tests/test_whole_chain\.py [^|&;]*--maxfail=3 [^|&;]*$')
        self.assertIn('timeout-minutes', chain)
        self.assertEqual(loaded['run'], 'python3 -I .github/scripts/loaded_modules.py $CHAIN_PATHS')

    def test_no_secret_and_no_signing(self):
        text = yaml.safe_dump(firmware._job(JOB))
        for forbidden in ('secrets.', 'GITHUB_TOKEN', 'sign_release', 'release_pub.pem', 'bench-key'):
            self.assertNotIn(forbidden, text)


class ItsPaths(unittest.TestCase):
    def test_every_one_is_there(self):
        tracked = subprocess.run(['git', 'ls-files', '--', *_paths()], cwd=REPO, check=True, capture_output=True, text=True).stdout.splitlines()
        for path in _paths():
            with self.subTest(path=path):
                self.assertTrue(any(name == path or path.endswith('/') and name.startswith(path) for name in tracked))

    def test_every_file_of_its_rig_starts_it(self):
        """What ``test_whole_chain.py`` takes from ``native/tests``, itself and through its rig, wherever the import stands."""
        tests = REPO / 'native' / 'tests'
        found, todo = set(), [tests / 'test_whole_chain.py', tests / 'conftest.py']
        while todo:
            path = todo.pop()
            if path in found:
                continue
            found.add(path)
            for name in re.findall(r'^\s*(?:from|import) (\w+)', path.read_text(encoding='utf-8'), re.M):
                todo += [p for p in (tests / f'{name}.py', tests / 'tools' / f'{name}.py') if p.exists()]
        self.assertGreater(len(found), 12)
        for path in sorted(p.relative_to(REPO).as_posix() for p in found):
            with self.subTest(path=path):
                self.assertTrue(path.startswith(tuple(_paths())))


class TheDecision(firmware.TheDecision):
    job = JOB
    starts_it = (*firmware.TheDecision.starts_it, 'native/engine/edubotics_robot/mjpeg.py', 'native/packaging/requirements-engine.linux.lock',
                 'native/tests/tools/family.py', 'native/tests/conftest.py',
                 'physical_ai_tools/physical_ai_server/physical_ai_server/workflow/trajectory_builder.py',
                 'physical_ai_tools/physical_ai_interfaces/srv/x.srv', 'robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py',
                 'robotis_ai_setup/gui/app/win_camera.py', '.github/workflows/ci.yml', '.github/scripts/loaded_modules.py')
    starts_nothing = ('docs/x.md', 'native/firmwarex/x.c', '.github/workflows/release.yml', 'native/bench/x.py', 'native/tests/test_kit_state.py',
                      'physical_ai_tools/physical_ai_manager/src/x.js', 'physical_ai_tools/physical_ai_server/test/x.py')


class WhatWasLoaded(unittest.TestCase):
    """``loaded_modules.py`` in a small checkout of its own."""

    def _run(self, compiled, paths, at_least=1):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('a/one.py', 'a/two.py', 'b/three.py', 'b/never_loaded.py'):
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text('x = 1\n', encoding='utf-8')
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'add', '-A'], cwd=root, check=True)
            for name in compiled:
                copy = root / name
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(b'')
            code = CHECK.read_text(encoding='utf-8').replace('AT_LEAST = 200', f'AT_LEAST = {at_least}')
            self.assertIn(f'AT_LEAST = {at_least}', code)
            (root / 'script.py').write_text(code, encoding='utf-8')
            return subprocess.run([sys.executable, '-I', 'script.py', *paths], cwd=root, capture_output=True, text=True, timeout=60)

    ALL = ('a/__pycache__/one.cpython-313.pyc', 'a/__pycache__/two.cpython-313-pytest-9.2.0.pyc', 'b/__pycache__/three.cpython-313.pyc',
           'c/__pycache__/nobody_s.cpython-313.pyc')

    def test_what_starts_the_job_is_enough(self):
        done = self._run(self.ALL, ['a/', 'b/'])
        self.assertEqual((done.returncode, done.stdout), (0, "3 modules of the repository were loaded, 0 of them outside the job's paths\n"))

    def test_a_module_outside_the_paths_is_named(self):
        done = self._run(self.ALL, ['a/'])
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r'(?m)^::error title=[^:]+::b/three\.py was loaded')
        self.assertNotIn('never_loaded', done.stdout)

    def test_too_few_copies_say_nothing(self):
        done = self._run(self.ALL[:1], ['a/', 'b/'], at_least=2)
        self.assertEqual(done.returncode, 1)
        self.assertIn('says nothing any more', done.stdout)


if __name__ == '__main__':
    unittest.main()
