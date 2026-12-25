# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The lock around the test files that reach the agent's images: it must be red for what it was made for."""

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parents[1]))

import no_real_pull  # noqa: E402

FILE = textwrap.dedent('''
    import subprocess, sys, threading, unittest
    sys.path[:0] = [{tests!r}, {setup!r}]
    import no_real_pull
    no_real_pull.left_behind.__defaults__ = (0.2,)
    setUpModule = no_real_pull.lock
    class T(unittest.TestCase):
        def test_it(self):
            {body}
    unittest.main()
''')


class TheLock(unittest.TestCase):
    def outcome(self, body):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.py"
            path.write_text(FILE.format(tests=str(TESTS), setup=str(TESTS.parents[1]), body=body), encoding="utf-8")
            r = subprocess.run([sys.executable, "-B", str(path)], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stderr

    def test_a_question_reaches_no_docker_and_is_no_fault(self):
        code, said = self.outcome('self.assertNotEqual(subprocess.run(["docker", "image", "inspect", "x"]).returncode, 0)')
        self.assertEqual(code, 0, said)

    def test_a_command_that_would_change_something_is_red(self):
        for command in ("image prune -f", "image rm x", "compose -f y up -d", "system dial-stdio", "run -d x", "tag a b"):
            with self.subTest(command=command):
                code, said = self.outcome(f'subprocess.run(["docker", *{command.split()!r}])')
                self.assertNotEqual(code, 0)
                self.assertIn("would have changed the Docker of this machine", said)

    def test_a_thread_that_outlives_its_test_is_red(self):
        code, said = self.outcome('threading.Thread(target=threading.Event().wait, args=(9,), name="agent-image-loader", '
                                  'daemon=True).start()')
        self.assertNotEqual(code, 0)
        self.assertIn("outlived their tests: ['agent-image-loader']", said)

    def test_what_only_asks(self):
        asks = ["info", "inspect -f {{.State.Status}} x", "images r --format {{.Tag}}", "compose -f y config -q", "network ls -q",
                "volume ls --format {{.Name}}", "image inspect x"]
        self.assertEqual(no_real_pull.changes(asks), [])
        self.assertEqual(no_real_pull.changes(["network rm x", "volume rm x", "pull x"]), ["network rm x", "volume rm x", "pull x"])


if __name__ == "__main__":
    unittest.main()
