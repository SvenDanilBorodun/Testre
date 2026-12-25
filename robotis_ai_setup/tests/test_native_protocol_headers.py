# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every source file under ``native/`` carries the proprietary header (spec B, B01 acceptance 7).

``test_licence_headers.py`` judges only files that carry a header; this one requires it, on
generated files too (``render.py`` writes it). ``build`` directories are skipped like there.
Two kinds of file are somebody else's and never gain ours: third-party code vendored byte for byte (``THIRD_PARTY``: rclpy 7.1.4's
scheduler, spec C C4-04, IDEA-C1 condition a), which keeps its own Apache-2.0 notice, and a file a tool makes out of a third party's
description (``GENERATED``: the numbers of WebView2's methods, out of Microsoft's IDL, C4-12a), which keeps their notice and has
their licence beside it. Nobody can put code of ours under that notice: it holds two literals, in the form its tool writes them, whose
digest only the tool changes; and the proof's Windows leg makes it again out of Microsoft's own package
(``test_host_on_windows.py::parts``).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_NATIVE = os.path.join(_REPO, "native")
EXTENSIONS = {".py", ".c", ".h", ".sh", ".ps1"}
SKIP_DIRS = {"node_modules", "build", "dist", ".git", "__pycache__", "output"}
HEAD_LINES = 30
PROPRIETARY_FIRST = re.compile(r"Copyright \d{4} Sven Danil Borodun \(EduBotics\)\. All rights reserved\.")
PROPRIETARY_TEXT = "Licence Agreement; see LICENSE at the repository root."
# The grant's line without its first word: whole, it would put a grant into this file's own header.
APACHE_TEXT = 'under the Apache License, Version 2.0 (the "License");'
OSRF = re.compile(r"^# Copyright 20\d\d Open Source Robotics Foundation, Inc\.$", re.MULTILINE)
THIRD_PARTY = frozenset(f"native/engine/compat_ros/rclpy/{name}.py"
                        for name in ("executors", "callback_groups", "task", "waitable"))
# The file made: the licence beside it, and the tool that makes it.
GENERATED = {"native/host/edubotics_host/webview2_api.py":
             ("native/host/edubotics_host/webview2_api.LICENSE.txt", "native/packaging/stage_host.py")}
MICROSOFT = "Copyright (C) Microsoft Corporation. All rights reserved."


def _read(rel):
    with open(os.path.join(_REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def _tool(rel):
    spec = importlib.util.spec_from_file_location(os.path.splitext(os.path.basename(rel))[0], os.path.join(_REPO, rel))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def what_is_not_the_tools(text, tool):
    """Why ``text`` is not what ``stage_host.py`` wrote, or ``''``."""
    pin = json.loads(tool.PIN.read_text("utf-8"))
    try:
        said, *tables = ast.parse(text).body
        names = [table.targets[0].id for table in tables if isinstance(table, ast.Assign) and len(table.targets) == 1]
        if len(names) != len(tables) or names != ["INTERFACES", "VALUES"] or not isinstance(ast.literal_eval(said.value), str):
            return "it holds more than its two tables"
        interfaces, values = (ast.literal_eval(table.value) for table in tables)
        again = tool.written(interfaces, values, pin["version"])
    except (AttributeError, SyntaxError, TypeError, ValueError):
        return "it holds more than two tables of literals"
    if again != text:
        return "something stands in it that its tables do not say"
    return "" if tool.digest_of(text) == pin["interface_table_sha256"] else "its tables were changed by hand"


def _sources():
    for dirpath, dirnames, filenames in os.walk(_NATIVE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if os.path.splitext(name)[1] in EXTENSIONS:
                yield os.path.join(dirpath, name)


class EveryNativeSourceHasTheProprietaryHeader(unittest.TestCase):
    def test_every_source_file(self):
        files = list(_sources())
        self.assertGreater(len(files), 10)
        for path in files:
            rel = os.path.relpath(path, _REPO).replace(os.sep, "/")
            with self.subTest(file=rel):
                with open(path, encoding="utf-8") as fh:
                    head = "".join(fh.readline() for _ in range(HEAD_LINES))
                if rel in THIRD_PARTY or rel in GENERATED:
                    continue
                self.assertRegex(head, PROPRIETARY_FIRST)
                self.assertIn(PROPRIETARY_TEXT, head)
                self.assertNotIn("Apache License", head)

    def test_the_vendored_third_party_files_keep_their_own_notice(self):
        for rel in sorted(THIRD_PARTY):
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), encoding="utf-8") as fh:
                    head = "".join(fh.readline() for _ in range(HEAD_LINES))
                self.assertRegex(head, OSRF)
                self.assertIn(APACHE_TEXT, head)
                self.assertNotRegex(head, PROPRIETARY_FIRST)
                self.assertNotIn("Modifications copyright", head)

    def test_a_generated_third_party_file_keeps_their_notice_and_has_their_licence_beside_it(self):
        self.assertFalse(set(GENERATED) & THIRD_PARTY)
        for rel, (licence, tool) in GENERATED.items():
            with self.subTest(file=rel):
                head, beside = _read(rel), _read(licence)
                self.assertTrue(head.startswith("# " + MICROSOFT))
                self.assertNotRegex(head, PROPRIETARY_FIRST)
                self.assertNotIn("EduBotics", head.replace("edubotics", ""))
                self.assertEqual(os.path.dirname(rel), os.path.dirname(licence), "where one goes, the other goes")
                self.assertIn(os.path.basename(licence), head)
                self.assertIn(tool, head)
                self.assertTrue(beside.startswith(MICROSOFT))
                for condition in ("Redistributions of source code must retain", "Redistributions in binary form must reproduce",
                                  "may not be used to endorse", "THIS SOFTWARE IS PROVIDED"):
                    self.assertIn(condition, beside)

    def test_nothing_of_ours_stands_under_their_notice(self):
        for rel, (_, tool) in GENERATED.items():
            with self.subTest(file=rel):
                self.assertEqual(what_is_not_the_tools(_read(rel), _tool(tool)), "")

    def test_whatever_is_added_to_it_is_seen(self):
        (rel, (_, tool)), = GENERATED.items()
        text, tool = _read(rel), _tool(tool)
        number = '    "PERMISSION_STATE_DENY": 2,\n'
        self.assertEqual(text.count(number), 1)
        for planted in (text + "\n\ndef ours():\n    return 1\n", text + "import os\n", text + "# a word of ours\n", text + "MORE = {}\n",
                        text.replace("INTERFACES = {", "INTERFACES = dict() or {"), text.replace(number, number.rstrip() + "  # a word\n"),
                        text.replace(number, number.replace("2", "1")), text.replace(number, number.replace("2", "1 + 1")),
                        text.replace("never edit it", "edit it"), text.replace('"IUnknown", (', '"IUnknown",  (', 1), text.replace("INTERFACES = {", "if True: INTERFACES = {"),
                        "", "INTERFACES = {}\n"):
            with self.subTest(planted=planted[-60:]):
                self.assertNotEqual(planted, text)
                self.assertNotEqual(what_is_not_the_tools(planted, tool), "")


if __name__ == "__main__":
    unittest.main()
