# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml's concurrency group cancels an older run of the same pull request only (RV2C-4, FVR-2).

Every other run (a push to ``main`` or a ``release/**`` branch, a dispatch) has a group of its own
(``github.run_id``). With ``github.ref`` as the fallback, every push to ``release/2.41`` shared one group,
so a second push shortly after the release's merge commit cancelled that commit's run, and the pre-tag
procedure's „ci.yml green on the push of M" read „cancelled". The class is ``main``'s ``TheConcurrency``
(``test_ci_firmware_build.py``), whose file this branch does not carry.
"""

import re
import unittest
from pathlib import Path

import yaml

CI = Path(__file__).resolve().parents[2] / '.github' / 'workflows' / 'ci.yml'


class TheConcurrency(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
