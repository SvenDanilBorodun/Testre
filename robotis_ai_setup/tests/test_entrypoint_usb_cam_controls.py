# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""OD-CAM-4 / mi-7 (release 2.41.10): every camera usb_cam records keeps a
constant frame rate and filters 50 Hz flicker.

usb_cam 0.8.1 sets neither, so ``entrypoint_omx.sh`` asks the driver itself
before it starts usb_cam for a slot: ``set_usb_cam_controls DEVICE NAME`` tries
``exposure_dynamic_framerate=0`` and then the older kernels'
``exposure_auto_priority=0``, and ``power_line_frequency=1`` (50 Hz). It is
best effort: a missing ``v4l2-ctl``, a control the camera lacks or a call that
hangs never stops the start, and each camera gets one log line. The tower slot
is skipped (``scene_camera_node.py`` asks for its own controls before every
open), and the native bridge (WSL2: the cameras are captured on Windows) never
calls it.

The function and the loop are run from the file under real bash with a fake
``v4l2-ctl`` on ``PATH``, never re-implemented here.
"""

import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

import test_entrypoint_scene_slot as slot

_ENTRYPOINT = slot._ENTRYPOINT
_DEVICE = '/dev/video7'
_RATE_NEW, _RATE_OLD, _POWER = ('exposure_dynamic_framerate=0', 'exposure_auto_priority=0',
                                'power_line_frequency=1')

# A stand-in v4l2-ctl: records its arguments, takes the controls named in
# V4L2_TAKES, hangs on those in V4L2_HANGS and refuses everything else.
_FAKE_V4L2_CTL = '''#!/bin/sh
echo "$*" >> "$V4L2_LOG"
for control; do :; done
case " $V4L2_HANGS " in *" $control "*) exec sleep 30 ;; esac
case " $V4L2_TAKES " in *" $control "*) exit 0 ;; esac
echo "unknown control" >&2
exit 1
'''


def _function_source():
    """The function's definition and the timeout it reads, from the file."""
    text = slot._read(_ENTRYPOINT)
    match = re.search(r'^set_usb_cam_controls\(\) \{\n.*?^\}\n', text, re.M | re.S)
    if match is None:
        raise AssertionError('entrypoint_omx.sh defines no set_usb_cam_controls')
    timeout = re.search(r'^USB_CAM_CONTROL_TIMEOUT_S=\d+\n', text, re.M)
    if timeout is None:
        raise AssertionError('entrypoint_omx.sh sets no USB_CAM_CONTROL_TIMEOUT_S')
    return timeout.group(0) + match.group(0)


def _require_timeout():
    if shutil.which('timeout') is None:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            raise AssertionError('no timeout(1) on the CI runner')
        raise unittest.SkipTest('needs coreutils timeout(1) on PATH')


class TheControlFunction(unittest.TestCase):

    def setUp(self):
        _require_timeout()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.bin = os.path.join(self.dir, 'bin')
        os.mkdir(self.bin)
        fake = os.path.join(self.bin, 'v4l2-ctl')
        with open(fake, 'w', encoding='utf-8') as handle:
            handle.write(_FAKE_V4L2_CTL)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.dir, 'calls')

    def run_function(self, takes=(), hangs=(), path=None, prelude='', timeout_s=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('V4L2_', 'USB_CAM_'))}
        env.update(V4L2_LOG=self.log, V4L2_TAKES=' '.join(takes), V4L2_HANGS=' '.join(hangs),
                   PATH=path if path is not None else self.bin + os.pathsep + os.environ['PATH'])
        script = (prelude + _function_source()
                  + (f'USB_CAM_CONTROL_TIMEOUT_S={timeout_s}\n' if timeout_s else '')
                  + f'set_usb_cam_controls {_DEVICE} gripper\necho "RETURNED $?"\n')
        result = subprocess.run([shutil.which('bash'), '-c', script], env=env,
                                capture_output=True, text=True, check=False, timeout=60)
        calls = []
        if os.path.exists(self.log):
            with open(self.log, encoding='utf-8') as handle:
                calls = handle.read().splitlines()
        lines = [line for line in result.stdout.splitlines() if not line.startswith('RETURNED ')]
        self.assertIn('RETURNED 0', result.stdout, result.stderr)
        return calls, lines

    def test_a_new_kernel_gets_the_constant_frame_rate_and_50_hz(self):
        calls, lines = self.run_function(takes=(_RATE_NEW, _POWER))
        self.assertEqual(calls, [f'-d {_DEVICE} -c {_RATE_NEW}', f'-d {_DEVICE} -c {_POWER}'])
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('[LAUNCH] '), lines[0])
        self.assertIn(_RATE_NEW, lines[0])
        self.assertIn(_POWER, lines[0])

    def test_an_older_kernel_takes_the_old_name(self):
        calls, lines = self.run_function(takes=(_RATE_OLD, _POWER))
        self.assertEqual(calls, [f'-d {_DEVICE} -c {_RATE_NEW}', f'-d {_DEVICE} -c {_RATE_OLD}',
                                 f'-d {_DEVICE} -c {_POWER}'])
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('[LAUNCH] '), lines[0])
        self.assertIn(_RATE_OLD, lines[0])

    def test_a_camera_that_takes_nothing_is_one_warning_and_the_start_goes_on(self):
        calls, lines = self.run_function(takes=())
        self.assertEqual(calls, [f'-d {_DEVICE} -c {_RATE_NEW}', f'-d {_DEVICE} -c {_RATE_OLD}',
                                 f'-d {_DEVICE} -c {_POWER}'])
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('[WARN] '), lines[0])
        self.assertIn('gripper', lines[0])

    def test_a_camera_without_anti_flicker_says_so_in_its_one_line(self):
        _calls, lines = self.run_function(takes=(_RATE_NEW,))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('[WARN] '), lines[0])
        self.assertIn('power_line_frequency', lines[0])

    def test_no_v4l2_ctl_is_one_warning_and_nothing_is_called(self):
        calls, lines = self.run_function(takes=(_RATE_NEW, _POWER), path=self.dir)
        self.assertEqual(calls, [])
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('[WARN] '), lines[0])
        self.assertIn('v4l2-ctl', lines[0])

    def test_a_hanging_call_is_bounded_by_the_timeout(self):
        started = time.monotonic()
        calls, lines = self.run_function(takes=(_POWER,), hangs=(_RATE_NEW,), timeout_s=1)
        self.assertLess(time.monotonic() - started, 15.0)
        self.assertEqual(calls, [f'-d {_DEVICE} -c {_RATE_NEW}', f'-d {_DEVICE} -c {_RATE_OLD}',
                                 f'-d {_DEVICE} -c {_POWER}'])
        self.assertEqual(len(lines), 1, lines)

    def test_set_e_never_ends_the_start(self):
        for takes in ((), (_RATE_NEW, _POWER)):
            with self.subTest(takes=takes):
                _calls, _lines = self.run_function(takes=takes, prelude='set -e\n')
        _calls, _lines = self.run_function(path=self.dir, prelude='set -e\n')

    def test_the_shipped_timeout_is_3_s(self):
        self.assertIn('USB_CAM_CONTROL_TIMEOUT_S=3\n', _function_source())


class TheLoopAsksBeforeUsbCam(unittest.TestCase):
    """The usb_cam loop under bash 4, as test_entrypoint_scene_slot runs it:
    every slot usb_cam starts is asked first, with the resolved device; the
    tower slot is not."""

    STUBS = ('wait_for_camera() { return 0; }\n'
             'ros2() { echo "USB_CAM $*"; }\n'
             'python3() { echo "TOWER $*"; }\n'
             'set_usb_cam_controls() { echo "CONTROLS $*"; }\n'
             'PIDS=""\n')

    def setUp(self):
        self.bash = slot._bash4()
        if self.bash is None:
            if os.environ.get('GITHUB_ACTIONS') == 'true':
                self.fail('no bash 4 on the CI runner: the usb_cam loop cannot be run')
            self.skipTest('needs bash >= 4 (the loop declares an associative array)')
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.devices = []
        for i in (1, 2):
            path = os.path.join(self.dir, f'video{i}')
            with open(path, 'w', encoding='utf-8'):
                pass
            self.devices.append(path)

    def run_loop_lines(self, profile):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('EDUBOTICS_', 'CAMERA_'))}
        for i, (device, name) in enumerate(zip(self.devices, ('gripper', 'scene')), 1):
            env[f'CAMERA_DEVICE_{i}'] = device
            env[f'CAMERA_NAME_{i}'] = name
        if profile is not None:
            env[slot.KEY] = profile
        script = self.STUBS + slot._function_source() + slot._usb_cam_loop() + 'wait\n'
        result = subprocess.run([self.bash, '-c', script], env=env, capture_output=True,
                                text=True, check=True)
        return [line for line in result.stdout.splitlines()
                if line.startswith(('CONTROLS ', 'USB_CAM ', 'TOWER '))]

    # The starts run in the background (`&`), so only the foreground calls'
    # order is fixed; where the call sits in the loop is read from the text.

    def test_every_usb_cam_slot_is_asked_with_its_device(self):
        lines = self.run_loop_lines('legacy')
        self.assertEqual([line for line in lines if line.startswith('CONTROLS ')],
                         [f'CONTROLS {self.devices[0]} gripper',
                          f'CONTROLS {self.devices[1]} scene'])
        self.assertEqual(sorted(line.split('video_device:=')[1].split()[0]
                                for line in lines if line.startswith('USB_CAM ')),
                         sorted(self.devices))

    def test_the_tower_slot_is_not_asked(self):
        lines = self.run_loop_lines('tower_v1')
        self.assertEqual([line for line in lines if line.startswith('CONTROLS ')],
                         [f'CONTROLS {self.devices[0]} gripper'])
        self.assertEqual(len([line for line in lines if line.startswith('TOWER ')]), 1, lines)

    def test_the_call_sits_after_the_tower_branch_and_before_the_usb_cam_start(self):
        loop = slot._usb_cam_loop()
        self.assertIn('set_usb_cam_controls "$device" "$name"', loop)
        call = loop.index('set_usb_cam_controls "$device" "$name"')
        tower = loop.index('python3 /usr/local/bin/scene_camera_node.py')
        self.assertLess(tower, call)
        self.assertLess(loop.index('continue', tower), call)
        self.assertLess(call, loop.index('ros2 launch open_manipulator_bringup'))


class TheNativeBridgeIsUntouched(unittest.TestCase):

    def test_the_native_bridge_branch_sets_no_control(self):
        text = slot._read(_ENTRYPOINT)
        start = text.index('if [ "$EDUBOTICS_CAMERA_SOURCE" = "native_bridge" ]; then')
        branch = text[start:text.index('\nelse\n', start)]
        self.assertNotIn('set_usb_cam_controls', branch)
        self.assertNotIn('v4l2-ctl', branch)

    def test_the_loop_calls_the_function_once(self):
        loop = slot._usb_cam_loop()
        self.assertEqual(len(re.findall(r'^\s*set_usb_cam_controls "\$device" "\$name"$',
                                        loop, re.M)), 1, loop)


if __name__ == '__main__':
    unittest.main()
