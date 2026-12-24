# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every OpenCV decode of a camera picture in the product ignores an EXIF orientation tag (2.41.14, WP-1).

The rule is the cloud decode's (``chunk_engine.decode_jpeg_rgb``) and the recorder's (cv_bridge's
``IMREAD_UNCHANGED``): a tag never turns or mirrors a picture. The tower camera's own JPEG passes through both capture
owners unchanged (the studio picture), and the split decodes it; every decode the repository does is therefore held
here, whatever file it lives in (outside the test directories). The fence reads the AST by the CALLED NAME, whatever
the receiver or alias (round 5, verify r4-2: ``import cv2 as cv``, ``self._cv2.``, ``from cv2 import imdecode`` and
``getattr`` all slipped past a fence that matched only ``cv2.<name>``):

- a call of ``imdecode``, ``imread``, ``imdecodemulti`` or ``imreadmulti``, as an attribute of any receiver or as a
  name imported from anywhere (under any alias), must pass its flags (``flags=`` by keyword for the two ``*multi``
  functions, whose positional flags move with the overload) as either ``IMREAD_UNCHANGED`` (which ignores the tag) or
  a ``|``-expression with ``IMREAD_IGNORE_ORIENTATION`` as one of its operands and nothing but names, attributes and
  integers below it: OR can only set the bit, while ``&``, ``^``, ``~``, a call or anything else could clear it;
- the flags must be written in the call itself: a flag in a variable, a parameter or a module constant cannot be proven
  and fails (round 6, verify r5-1: a module constant re-bound under an ``if``, in a ``try``, through ``global``, by
  unpacking or by ``globals()`` passed a constant exception that counted only plain top-level assignments), as does a
  call without flags (``IMREAD_COLOR`` follows the tag);
- any other reference to those four names (``getattr(cv2, 'imdecode')``, ``decode = cv2.imdecode``) fails: the fence
  could not see the flags of the call that follows.

Outside its reach (verify r5-b), so a review must catch them: a lookup it cannot read as a name, such as
``cv2.__dict__['imdecode']``, ``vars(cv2)['imdecode']``, a computed ``getattr`` name, ``operator.methodcaller``,
``eval``, and redefining or monkeypatching the names themselves (a local ``IMREAD_UNCHANGED``, ``setattr(cv2, ...)``,
a patched ``cv2.imdecode``; verify r6-a). The opposite error fails loudly: another library's ``imread`` or ``imdecode`` is held to the same rule.

The behaviour behind each flag is proven per call site in test_scene_split.py (``ExifOrientation``),
test_scene_capture_worker.py, test_scene_camera_node.py and the server's test/test_decode_ignores_exif.py.

Decodes that are not OpenCV calls of this repository, and why they cannot follow a tag into data (the decode list):
- the recorder's cv_bridge (``compressed_imgmsg_to_cv2``, on ``release/2.41``) decodes with ``IMREAD_UNCHANGED``,
  which ignores the tag (the server's decode goldens hold that in a robot image); ``main``'s recorder decodes with
  cv2 itself (``data_converter.py``) and is held above;
- the Windows bridge's decoded fallback is Media Foundation's, and it runs only for a camera mode that is not MJPG,
  whose frames carry no EXIF;
- OpenCV's V4L2 backend decodes MJPEG with ``IMREAD_COLOR`` (``cap_v4l.cpp``), which follows a tag; the tower node
  opens with ``CONVERT_RGB`` 0 and reaches it only if the backend ignored that;
- the Pi agent's System-page camera preview (``pi_agent/agent.py::_PreviewCapture``) opens a camera with
  ``CONVERT_RGB`` on, so that V4L2 decode turns a tagging camera's preview: display only, never data
  (``docs/KNOWN-ISSUES.md``; OpenCV's ``CAP_PROP_ORIENTATION_AUTO`` is documented for the FFmpeg and AVFoundation
  backends only);
- usb_cam's ``mjpeg2rgb`` is libavcodec's MJPEG decoder, which has no EXIF transform;
- every outside frame is re-encoded by ``cv2.imencode``, which writes no EXIF, before any page or recorder sees it.
"""

import ast
import os
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
_ROOTS = ('robotis_ai_setup', 'physical_ai_tools', 'tools', 'native')
_SKIP_DIRS = {'tests', 'test', 'node_modules', '.git', '__pycache__', 'dist', 'build'}
DECODES = frozenset({'imdecode', 'imread', 'imdecodemulti', 'imreadmulti'})
# The positional index of the flags argument where it does not move with an overload.
_FLAGS_POSITION = {'imdecode': 1, 'imread': 1}


def _python_files():
    for root in _ROOTS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(_REPO, root)):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            for name in filenames:
                if name.endswith('.py'):
                    yield os.path.join(dirpath, name)


def _last_name(node):
    """``IMREAD_X`` of ``cv2.IMREAD_X`` / ``cv.IMREAD_X`` / ``self._cv2.IMREAD_X`` / a bare ``IMREAD_X``, else None."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _or_leaves(node):
    """The leaves of a pure ``|``-tree, or None when any node in it is not ``|`` or a plain leaf."""
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, ast.BitOr):
            return None
        left, right = _or_leaves(node.left), _or_leaves(node.right)
        return None if left is None or right is None else left + right
    if isinstance(node, (ast.Name, ast.Attribute)) or (isinstance(node, ast.Constant) and type(node.value) is int):
        return [node]
    return None


def flags_ignore_orientation(node):
    """True when the flags expression, written in the call, provably ignores the EXIF orientation."""
    if node is None:
        return False
    if _last_name(node) == 'IMREAD_UNCHANGED':
        return True
    leaves = _or_leaves(node)
    return bool(leaves) and any(_last_name(leaf) == 'IMREAD_IGNORE_ORIENTATION' for leaf in leaves)


def _flags_of(call, name):
    for keyword in call.keywords:
        if keyword.arg == 'flags':
            return keyword.value
    position = _FLAGS_POSITION.get(name)
    if position is not None and len(call.args) > position:
        return call.args[position]
    return None


def violations(source):
    """[(line, reason)] of every decode in ``source`` the rule cannot prove (see the module docstring)."""
    tree = ast.parse(source)
    aliases = {}                                   # a local name bound to one of the decode functions
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in DECODES:
                    aliases[alias.asname or alias.name] = alias.name
                elif alias.name == '*':
                    aliases.update({name: name for name in DECODES})
    found, call_funcs = [], set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == 'getattr' and len(node.args) > 1 \
                and isinstance(node.args[1], ast.Constant) and node.args[1].value in DECODES:
            found.append((node.lineno, f'getattr(…, {node.args[1].value!r}): the flags cannot be read'))
            continue
        name = func.attr if isinstance(func, ast.Attribute) and func.attr in DECODES else (
            aliases.get(func.id) if isinstance(func, ast.Name) else None)
        if name is None:
            continue
        call_funcs.add(id(func))
        flags = _flags_of(node, name)
        if not flags_ignore_orientation(flags):
            shown = 'no flags' if flags is None else ast.unparse(flags)
            found.append((node.lineno, f'{name}({shown}) may follow an EXIF orientation tag'))
    for node in ast.walk(tree):
        is_reference = ((isinstance(node, ast.Attribute) and node.attr in DECODES)
                        or (isinstance(node, ast.Name) and node.id in aliases))
        if is_reference and isinstance(node.ctx, ast.Load) and id(node) not in call_funcs:
            found.append((node.lineno, f'{_last_name(node)} referenced outside a call: the flags cannot be read'))
    return sorted(found)


class EveryCameraDecodeIgnoresExif(unittest.TestCase):

    def test_every_opencv_decode_ignores_the_orientation_tag(self):
        wrong, files = [], set()
        for path in _python_files():
            with open(path, encoding='utf-8') as fh:
                source = fh.read()
            if not any(name in source for name in DECODES):
                continue
            try:
                found = violations(source)
            except SyntaxError:
                continue
            rel = os.path.relpath(path, _REPO)
            files.add(rel)
            wrong += [(rel, line, reason) for line, reason in found]
        for must in ('robotis_ai_setup/gui/app/scene_split.py',
                     'robotis_ai_setup/docker/open_manipulator/scene_split.py',
                     'physical_ai_tools/physical_ai_server/physical_ai_server/workflow/studio_camera.py',
                     'tools/bench_scene_split.py'):
            self.assertIn(must, files, 'the scan found too little to mean anything')
        self.assertEqual(wrong, [], 'these decodes may follow an EXIF orientation tag')


class TheFenceSeesEveryKnownBypass(unittest.TestCase):
    """Round 5 (verify r4-2) and round 6 (verify r5-1): each of these slipped past an earlier fence; each is caught now."""

    BYPASSES = {
        'an alias': 'import cv2 as cv\ndef f(b):\n    return cv.imdecode(b, cv.IMREAD_COLOR)\n',
        'a self receiver': ('class A:\n    def f(self, b):\n'
                            '        return self._cv2.imdecode(b, self._cv2.IMREAD_COLOR)\n'),
        'from cv2 import': 'from cv2 import imdecode\ndef f(b):\n    return imdecode(b, 1)\n',
        'from cv2 import ... as': 'from cv2 import imread as load\ndef f(p):\n    return load(p)\n',
        'from cv2 import *': 'from cv2 import *\ndef f(b):\n    return imdecode(b, IMREAD_COLOR)\n',
        'getattr': 'import cv2\ndef f(b):\n    return getattr(cv2, "imdecode")(b, cv2.IMREAD_COLOR)\n',
        'a stored reference': 'import cv2\ndecode = cv2.imdecode\n',
        'imdecodemulti': 'import cv2\ndef f(b):\n    return cv2.imdecodemulti(b, cv2.IMREAD_COLOR)\n',
        'imreadmulti': 'import cv2\ndef f(p):\n    return cv2.imreadmulti(p)\n',
        'imreadmulti, positional flags': ('import cv2\ndef f(p):\n'
                                          '    return cv2.imreadmulti(p, [], cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'a masked flag': ('import cv2\ndef f(b):\n'
                          '    return cv2.imdecode(b, cv2.IMREAD_COLOR & ~cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'an AND inside the OR': ('import cv2\ndef f(b):\n'
                                 '    return cv2.imdecode(b, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION & 0)\n'),
        'a NOT leaf': ('import cv2\ndef f(b):\n'
                       '    return cv2.imdecode(b, ~cv2.IMREAD_IGNORE_ORIENTATION | cv2.IMREAD_COLOR)\n'),
        'an XOR': ('import cv2\ndef f(b):\n'
                   '    return cv2.imdecode(b, cv2.IMREAD_COLOR ^ cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'a parameter': 'import cv2\ndef f(b, flags):\n    return cv2.imdecode(b, flags)\n',
        'a local variable': ('import cv2\ndef f(b):\n    flags = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                             '    return cv2.imdecode(b, flags)\n'),
        'no flags': 'import cv2\ndef f(b):\n    return cv2.imdecode(b)\n',
        'a reassigned module constant': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                         'F = cv2.IMREAD_COLOR\ndef f(b):\n    return cv2.imdecode(b, F)\n'),
        # round 6 (verify r5-1): each of these passed the module-constant exception of round 5
        'a module constant re-bound under an if': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                   'if True:\n    F = cv2.IMREAD_COLOR\n'
                                                   'def f(b):\n    return cv2.imdecode(b, F)\n'),
        'a module constant re-bound in a try': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                'try:\n    F = cv2.IMREAD_COLOR\nexcept Exception:\n    pass\n'
                                                'def f(b):\n    return cv2.imdecode(b, F)\n'),
        'a module constant re-bound through global': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                      'def g():\n    global F\n    F = cv2.IMREAD_COLOR\n'
                                                      'def f(b):\n    return cv2.imdecode(b, F)\n'),
        'a parameter shadowing a module constant': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                    'def f(b, F=cv2.IMREAD_COLOR):\n    return cv2.imdecode(b, F)\n'),
        'a module constant re-bound by unpacking': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                    'F, G = cv2.IMREAD_COLOR, 0\n'
                                                    'def f(b):\n    return cv2.imdecode(b, F)\n'),
        'a module constant re-bound through globals()': ('import cv2\nF = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                                         'globals()["F"] = cv2.IMREAD_COLOR\n'
                                                         'def f(b):\n    return cv2.imdecode(b, F)\n'),
        'a module constant, never re-bound': ('import cv2\nHALF = cv2.IMREAD_REDUCED_COLOR_2 | cv2.IMREAD_IGNORE_ORIENTATION\n'
                                              'def f(b):\n    return cv2.imdecode(b, HALF)\n'),
    }
    ACCEPTED = {
        'the split': ('import cv2\ndef f(b):\n'
                      '    return cv2.imdecode(b, cv2.IMREAD_REDUCED_COLOR_2 | cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'an alias': 'import cv2 as cv\ndef f(b):\n    return cv.imdecode(b, cv.IMREAD_COLOR | cv.IMREAD_IGNORE_ORIENTATION)\n',
        'a self receiver, by keyword': ('class A:\n    def f(self, b):\n        return self._cv2.imdecode(\n'
                                        '            b, flags=self._cv2.IMREAD_COLOR | self._cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'IMREAD_UNCHANGED': 'from cv2 import imread, IMREAD_UNCHANGED\ndef f(p):\n    return imread(p, IMREAD_UNCHANGED)\n',
        'imreadmulti by keyword': ('import cv2\ndef f(p):\n'
                                   '    return cv2.imreadmulti(p, flags=cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)\n'),
        'not a decode': 'import cv2\ndef f(img):\n    return cv2.imencode(".jpg", img)\n',
    }

    def test_every_bypass_is_caught(self):
        for name, source in self.BYPASSES.items():
            with self.subTest(bypass=name):
                self.assertNotEqual(violations(source), [], f'{name} slipped past the fence')

    def test_every_proven_decode_passes(self):
        for name, source in self.ACCEPTED.items():
            with self.subTest(decode=name):
                self.assertEqual(violations(source), [])


if __name__ == '__main__':
    unittest.main()
