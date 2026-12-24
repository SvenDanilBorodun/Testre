# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The recorded window in lockstep with the fixture contract (BUILD-SPEC-2.41.13 WP-W).

``scene_split.py`` (both twins) cuts the outside frame out of the tower camera's
picture; the server maps every outside pixel back through the contract's
``OUTSIDE`` (``autocal/service.py::studio_pixel`` / ``outside_pixel``) and the
lens and the arm check work on the contract's ``CAPTURE``. Until 2.41.14 no test
held the two equal: a window changed in one place only would have put every
Roboter-Studio click and overlay beside the object. Here
``(WINDOW_X0, WINDOW_Y0, WINDOW_W, WINDOW_H, OUT_W, OUT_H)`` equals ``OUTSIDE``
and ``(CAPTURE_W, CAPTURE_H, CAPTURE_FPS)`` equals ``CAPTURE``, in both twins.

Deps-free: both modules are standard library only at their top (scene_split
imports numpy and cv2 inside its pixel functions), loaded by file path.
"""

import importlib.util
import pathlib
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
CONTRACT = REPO / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server' / 'workflow' / 'scene_fixture.py'
TWINS = (REPO / 'robotis_ai_setup' / 'gui' / 'app' / 'scene_split.py',
         REPO / 'robotis_ai_setup' / 'docker' / 'open_manipulator' / 'scene_split.py')


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheWindowIsTheContracts(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        for path in (CONTRACT,) + TWINS:
            if not path.is_file():
                raise AssertionError(f'missing: {path.relative_to(REPO)}')
        cls.sf = _load(CONTRACT, '_edubotics_window_lockstep_scene_fixture')

    def test_the_window_and_the_outside_size(self):
        o = self.sf.OUTSIDE
        want = (o['window_x0'], o['window_y0'], o['window_w'], o['window_h'], o['width'], o['height'])
        for path in TWINS:
            with self.subTest(copy=path.relative_to(REPO).as_posix()):
                ss = _load(path, f'_edubotics_window_lockstep_{path.parent.name}')
                self.assertEqual((ss.WINDOW_X0, ss.WINDOW_Y0, ss.WINDOW_W, ss.WINDOW_H, ss.OUT_W, ss.OUT_H), want)

    def test_the_capture(self):
        c = self.sf.CAPTURE
        for path in TWINS:
            with self.subTest(copy=path.relative_to(REPO).as_posix()):
                ss = _load(path, f'_edubotics_capture_lockstep_{path.parent.name}')
                self.assertEqual((ss.CAPTURE_W, ss.CAPTURE_H, ss.CAPTURE_FPS), (c['width'], c['height'], c['fps']))
                self.assertEqual(c['fourcc'], 'MJPG')
                self.assertIn('|MJPG|', ss.PROFILE_STRING)


if __name__ == '__main__':
    unittest.main()
