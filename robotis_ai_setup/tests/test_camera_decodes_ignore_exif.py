# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every OpenCV decode of a camera picture in the product ignores an EXIF orientation tag (2.41.14, WP-1).

The rule is the cloud decode's (``chunk_engine.decode_jpeg_rgb``) and the recorder's (cv_bridge's
``IMREAD_UNCHANGED``): a tag never turns or mirrors a picture. The tower camera's own JPEG passes through both capture
owners unchanged (the studio picture), and the split decodes it; every decode the repository does is therefore held
here, by its flags, whatever file it lives in: a ``cv2.imdecode`` / ``cv2.imread`` call outside a test directory must
pass ``IMREAD_IGNORE_ORIENTATION`` in its flags or read ``IMREAD_UNCHANGED`` (which ignores the tag too). A call
without flags decodes with ``IMREAD_COLOR``, which follows the tag, and fails here. The behaviour behind each flag is
proven per call site in test_scene_split.py (``ExifOrientation``), test_scene_capture_worker.py,
test_scene_camera_node.py and the server's test/test_decode_ignores_exif.py.

Decodes that are not OpenCV calls in this repository, and why they cannot follow a tag (the round's decode list):
- the recorder's cv_bridge (``compressed_imgmsg_to_cv2``, on ``release/2.41``) decodes with ``IMREAD_UNCHANGED``,
  which ignores the tag (the server's decode goldens hold that in a robot image); ``main``'s recorder decodes with
  cv2 itself (``data_converter.py``) and is held above;
- the Windows bridge's decoded fallback is Media Foundation's, and it runs only for a camera mode that is not MJPG,
  whose frames carry no EXIF;
- OpenCV's V4L2 backend would decode on the Pi only if it ignored ``CONVERT_RGB`` 0;
- usb_cam's ``mjpeg2rgb`` is libavcodec's MJPEG decoder, which has no EXIF transform;
- every outside frame is re-encoded by ``cv2.imencode``, which writes no EXIF, before any page or recorder sees it.
"""

import ast
import os
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
_ROOTS = ('robotis_ai_setup', 'physical_ai_tools', 'tools', 'native')
_SKIP_DIRS = {'tests', 'test', 'node_modules', '.git', '__pycache__', 'dist', 'build'}
_DECODES = {'imdecode', 'imread'}


def _python_files():
    for root in _ROOTS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(_REPO, root)):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            for name in filenames:
                if name.endswith('.py'):
                    yield os.path.join(dirpath, name)


def _decode_calls():
    """[(relative path, line, flags source or None)] of every cv2.imdecode / cv2.imread call."""
    found = []
    for path in _python_files():
        with open(path, encoding='utf-8') as fh:
            source = fh.read()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in _DECODES and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == 'cv2'):
                flags = node.args[1] if len(node.args) > 1 else next(
                    (k.value for k in node.keywords if k.arg == 'flags'), None)
                found.append((os.path.relpath(path, _REPO), node.lineno,
                              None if flags is None else ast.unparse(flags)))
    return found


def _ignores_orientation(flags_source, constants):
    """True when the flags expression names IMREAD_IGNORE_ORIENTATION, is IMREAD_UNCHANGED, or is a module constant
    whose own expression does."""
    if flags_source is None:
        return False
    if 'IMREAD_IGNORE_ORIENTATION' in flags_source or flags_source == 'cv2.IMREAD_UNCHANGED':
        return True
    return 'IMREAD_IGNORE_ORIENTATION' in constants.get(flags_source, '')


def _module_constants(path):
    with open(os.path.join(_REPO, path), encoding='utf-8') as fh:
        tree = ast.parse(fh.read())
    return {t.id: ast.unparse(node.value) for node in tree.body if isinstance(node, ast.Assign)
            for t in node.targets if isinstance(t, ast.Name)}


class EveryCameraDecodeIgnoresExif(unittest.TestCase):

    def test_every_opencv_decode_ignores_the_orientation_tag(self):
        calls = _decode_calls()
        self.assertGreaterEqual(len(calls), 7, f'the scan found too few decodes to mean anything: {calls}')
        files = {path for path, _line, _flags in calls}
        for must in ('robotis_ai_setup/gui/app/scene_split.py',
                     'robotis_ai_setup/docker/open_manipulator/scene_split.py',
                     'physical_ai_tools/physical_ai_server/physical_ai_server/workflow/studio_camera.py'):
            self.assertIn(must, files)
        wrong = [(path, line, flags) for path, line, flags in calls
                 if not _ignores_orientation(flags, _module_constants(path))]
        self.assertEqual(wrong, [], 'these decodes follow an EXIF orientation tag')


if __name__ == '__main__':
    unittest.main()
