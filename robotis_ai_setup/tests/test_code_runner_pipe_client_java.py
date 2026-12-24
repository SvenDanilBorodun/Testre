# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Java client over the run's pipe (spec C, C6-02), run by a real JVM.

On Windows ``CODE_RPC_SOCKET`` holds the name of a named pipe and ``RpcClient`` opens it as a file. Off
Windows such a name is an ordinary relative file name, so this test puts a pseudo terminal there
(raw: one duplex stream of bytes, like a pipe's client end) and answers as the robot would. It
proves the client's own half: which transport the address picks, the frames both ways through one
file, the wait for a pipe that is not free yet and the German sentence when the robot is gone. That
Windows opens a pipe so is the JDK's (``FileDispatcherImpl.c``: ReadFile, WriteFile, ERROR_BROKEN_PIPE
is the end) and is run inside the container by C6-03.

Needs a JDK ≥ 17 like ``test_robot_api_examples_java.py``; ``EDUBOTICS_REQUIRE_JAVAC=1`` makes its
absence a failure. Standard library only.
"""

import json
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import unittest

_JAVA_DIR = (pathlib.Path(__file__).resolve().parents[1] / 'docker' / 'code_runner' / 'runner' / 'java' / 'edubotics')
_ADDRESS = '\\\\.\\pipe\\edubotics-rpc-0123'
_TOKEN = 'a' * 32
_JVM_TIMEOUT_S = 120
_PROGRAM = '''
import edubotics.Robot;
public class Programm {
    public static void main(String[] args) {
        Robot.log("Größe aus Java");
        System.out.println("Zähler " + Robot.counterGet("Punkte"));
        try {
            Robot.log("verloren");
        } catch (RuntimeException e) {
            System.out.println(e.getMessage());
        }
    }
}
'''


def _find_javac():
    # test_robot_api_examples_java.py::_find_javac (tests/ is no package).
    home = os.environ.get('JAVA_HOME_21_X64')
    for javac in (os.environ.get('EDUBOTICS_JAVAC'), home and os.path.join(home, 'bin', 'javac'),
                  shutil.which('javac')):
        if not javac or not os.path.isfile(javac):
            continue
        out = subprocess.run([javac, '-version'], capture_output=True, text=True, timeout=30)
        words = (out.stdout + out.stderr).split()
        java = os.path.join(os.path.dirname(javac), 'java')
        if out.returncode == 0 and len(words) > 1 and int(words[1].split('.')[0]) >= 17 and os.path.isfile(java):
            return javac, java
    return None


_JAVAC = _find_javac()


class _Robot:
    """The server's half of the file: answers three frames, then hangs up."""

    def __init__(self, folder):
        import pty
        import tty
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.link = pathlib.Path(folder) / _ADDRESS
        self.link.symlink_to(folder)           # a name that cannot be opened yet, like a busy pipe's
        self.frames = []
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _read(self, size):
        data = b''
        while len(data) < size:
            data += os.read(self.master, size - len(data))
        return data

    def _serve(self):
        time.sleep(1.0)
        free = self.link.with_name('free')
        free.symlink_to(os.ttyname(self.slave))
        os.replace(free, self.link)
        for result in (None, None, 7):
            frame = json.loads(self._read(struct.unpack('>I', self._read(4))[0]))
            self.frames.append(frame)
            body = json.dumps({'id': frame['id'], 'ok': True, 'r': result}).encode('utf-8')
            os.write(self.master, struct.pack('>I', len(body)) + body)
        self._read(4)                          # the next call has begun: now the robot is gone
        os.close(self.master)


@unittest.skipIf(os.name == 'nt', 'a pseudo terminal is POSIX; on Windows the real pipe is C6-03\'s matrix')
@unittest.skipUnless(_JAVAC or os.environ.get('EDUBOTICS_REQUIRE_JAVAC') == '1',
                     'no JDK >= 17 (set EDUBOTICS_JAVAC, or EDUBOTICS_REQUIRE_JAVAC=1 to fail)')
class JavaClientOverAPipe(unittest.TestCase):
    def _ran(self, folder, meanwhile=None):
        """The program, built with the shipped client, in ``folder``."""
        self.assertIsNotNone(_JAVAC, 'EDUBOTICS_REQUIRE_JAVAC=1 but no JDK >= 17 was found')
        javac, java = _JAVAC
        pathlib.Path(folder, 'Programm.java').write_text(_PROGRAM, encoding='utf-8')
        sources = [str(p) for p in sorted(_JAVA_DIR.glob('*.java')) if p.name != 'SmokeMain.java']
        built = subprocess.run([javac, '-encoding', 'UTF-8', '-d', folder, *sources, 'Programm.java'], cwd=folder,
                               capture_output=True, text=True, timeout=_JVM_TIMEOUT_S)
        self.assertEqual(built.returncode, 0, built.stderr)
        if meanwhile is not None:
            meanwhile()
        return subprocess.run([java, '-Dstdout.encoding=UTF-8', '-Dstderr.encoding=UTF-8', '-cp', folder, 'Programm'], cwd=folder,
                              env={**os.environ, 'CODE_RPC_SOCKET': _ADDRESS, 'CODE_RUN_TOKEN': _TOKEN},
                              capture_output=True, encoding='utf-8', timeout=_JVM_TIMEOUT_S)

    def test_a_pipe_that_does_not_open_is_told_with_its_reason(self):
        with tempfile.TemporaryDirectory(prefix='edu-java-pipe-') as folder:
            pathlib.Path(folder, _ADDRESS).symlink_to(folder)
            ran = self._ran(folder)
        lines = ran.stderr.splitlines()
        self.assertTrue(lines and lines[0].startswith("the robot's pipe does not open: "), ran.stderr)
        self.assertIn('directory', lines[0])
        self.assertIn('Keine Verbindung zum Roboter', ran.stderr)

    def test_a_java_program_calls_the_robot_over_a_pipe(self):
        with tempfile.TemporaryDirectory(prefix='edu-java-pipe-') as folder:
            robot = _Robot(folder)
            ran = self._ran(folder, robot.thread.start)
            robot.thread.join(10)
            os.close(robot.slave)
        self.assertEqual((ran.returncode, ran.stderr), (0, ''))
        self.assertEqual(ran.stdout.splitlines(), ['Zähler 7', 'Die Verbindung zum Roboter ist abgebrochen.'])
        self.assertEqual([(f['m'], f['a']) for f in robot.frames],
                         [('__hello', [_TOKEN]), ('log', ['Größe aus Java']), ('counter_get', ['Punkte'])])


if __name__ == '__main__':
    unittest.main()
