#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every picture our nodes publish must reach web_video_server: RELIABLE, never best effort.

The page shows a robot's picture through web_video_server (``/video/stream``),
which subscribes RELIABLE. A RELIABLE subscription does not match a BEST_EFFORT
publisher, so a best-effort picture reaches the page as NOTHING — no error, a
black box. The camera ingest node learned this first (CLAUDE.md: „web_video_server
drops BEST_EFFORT publishers silently"); 2.41.4 then shipped the Kamera-Tafel's live
picture best effort anyway, and its unit test pinned the wrong value, so every
robot showed a black picture until 2.41.7.

This test reads every ``create_publisher`` of a ``CompressedImage`` or ``Image`` in
the server package and the arm container's scripts and requires its QoS to be
provably RELIABLE: an inline ``QoSProfile(..., reliability=ReliabilityPolicy.RELIABLE)``,
a local variable last bound to one in the same function, or a bare depth (rclpy's
default profile is RELIABLE). Anything it cannot judge fails: write the
reliability out. Subscriptions are not judged (the recorder's sensor
subscriptions are best effort on purpose).
"""
import ast
import os
import unittest

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ROOTS = (
    os.path.join(_REPO, 'physical_ai_tools', 'physical_ai_server', 'physical_ai_server'),
    os.path.join(_REPO, 'robotis_ai_setup', 'docker', 'open_manipulator'),
)
_IMAGE_TYPES = {'CompressedImage', 'Image'}
# The image publishers that exist today: the scan must find at least this many,
# so a moved or renamed tree cannot turn the test into a check of nothing.
_MIN_IMAGE_PUBLISHERS = 5


def _python_files():
    for root in _ROOTS:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ('test', '__pycache__')]
            for name in filenames:
                if name.endswith('.py'):
                    yield os.path.join(dirpath, name)


def _name_of(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _qos_verdict(profile):
    """'reliable', 'best_effort' or None (cannot judge) for a ``QoSProfile(...)`` call."""
    if not (isinstance(profile, ast.Call) and _name_of(profile.func) == 'QoSProfile'):
        return None
    for keyword in profile.keywords:
        if keyword.arg == 'reliability':
            value = keyword.value
            if isinstance(value, ast.Attribute) and _name_of(value.value) == 'ReliabilityPolicy':
                if value.attr == 'RELIABLE':
                    return 'reliable'
                if value.attr == 'BEST_EFFORT':
                    return 'best_effort'
            return None
    # QoSProfile without a reliability keyword: rclpy's default is RELIABLE.
    return 'reliable'


def _enclosing_assignments(tree):
    """Map every Call node to the function body it sits in (for resolving a local QoS name)."""
    owner = {}
    for function in ast.walk(tree):
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(function):
                if isinstance(node, ast.Call):
                    owner.setdefault(id(node), function)
    return owner


def _resolve_name(function, name, before_line):
    """The last ``name = <expr>`` in ``function`` before ``before_line``, or None."""
    found = None
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and node.lineno < before_line:
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    if found is None or node.lineno > found.lineno:
                        found = node
    return found.value if found is not None else None


def judge_source(source, filename='<source>'):
    """Return (image_publishers_found, problems) for one Python source text."""
    tree = ast.parse(source, filename=filename)
    owner = _enclosing_assignments(tree)
    found = 0
    problems = []
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and _name_of(call.func) == 'create_publisher'):
            continue
        if not call.args or _name_of(call.args[0]) not in _IMAGE_TYPES:
            continue
        found += 1
        where = f'{filename}:{call.lineno}'
        qos = call.args[2] if len(call.args) >= 3 else None
        for keyword in call.keywords:
            if keyword.arg == 'qos_profile':
                qos = keyword.value
        if qos is None:
            problems.append(f'{where}: no QoS given')
            continue
        if isinstance(qos, ast.Constant) and isinstance(qos.value, int):
            continue  # a bare depth: rclpy's default profile is RELIABLE
        if isinstance(qos, ast.Name):
            function = owner.get(id(call))
            bound = _resolve_name(function, qos.id, call.lineno) if function else None
            if bound is None:
                problems.append(f'{where}: QoS „{qos.id}" cannot be resolved in its function')
                continue
            qos = bound
        verdict = _qos_verdict(qos)
        if verdict == 'best_effort':
            problems.append(f'{where}: a picture published BEST_EFFORT never reaches web_video_server')
        elif verdict is None:
            problems.append(f'{where}: the QoS cannot be judged — write reliability=ReliabilityPolicy.RELIABLE')
    return found, problems


class StreamedPicturesAreReliable(unittest.TestCase):

    def test_every_image_publisher_is_reliable(self):
        total = 0
        problems = []
        for path in _python_files():
            with open(path, encoding='utf-8') as handle:
                source = handle.read()
            if 'create_publisher' not in source:
                continue
            found, file_problems = judge_source(source, os.path.relpath(path, _REPO))
            total += found
            problems.extend(file_problems)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(
            total, _MIN_IMAGE_PUBLISHERS,
            f'only {total} image publishers found; the scan no longer sees the trees it guards')


class TheGuardHasTeeth(unittest.TestCase):
    """The checker refuses the exact line 2.41.4 shipped, and the shapes it cannot judge."""

    def test_the_2_41_4_preview_publisher_is_refused(self):
        source = (
            'def _init(self):\n'
            '    from sensor_msgs.msg import CompressedImage\n'
            '    self._calibration_preview_publisher = self.create_publisher(\n'
            "        CompressedImage, 'x/compressed',\n"
            '        QoSProfile(depth=1, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.BEST_EFFORT))\n'
        )
        found, problems = judge_source(source)
        self.assertEqual(found, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn('BEST_EFFORT', problems[0])

    def test_a_best_effort_local_profile_is_refused(self):
        source = (
            'def _init(self):\n'
            '    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)\n'
            "    self.pub = self.create_publisher(Image, 'x', qos)\n"
        )
        self.assertEqual(len(judge_source(source)[1]), 1)

    def test_an_unjudgeable_profile_is_refused(self):
        source = (
            'def _init(self, profile):\n'
            "    self.pub = self.create_publisher(CompressedImage, 'x', profile)\n"
        )
        self.assertEqual(len(judge_source(source)[1]), 1)

    def test_reliable_shapes_pass(self):
        source = (
            'def _init(self):\n'
            '    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)\n'
            "    self.a = self.create_publisher(CompressedImage, 'a', qos)\n"
            "    self.b = self.create_publisher(Image, 'b', 10)\n"
            "    self.c = self.create_publisher(CompressedImage, 'c', QoSProfile(depth=2))\n"
            "    self.d = self.create_publisher(String, 'd', QoSProfile(depth=1,"
            ' reliability=ReliabilityPolicy.BEST_EFFORT))\n'
        )
        self.assertEqual(judge_source(source), (3, []))


if __name__ == '__main__':
    unittest.main()
