# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two branches that each accept a memory change merge without a conflict on their reasons; a
structural change can conflict once and is regenerated.

`tests/tools/claude_md_snapshot.py --accept "<why>"` keeps the snapshot's per-file line
hashes (every line, blank lines included, so a line edit merges like the text it fences:
`TheHashesMergeLikeTheText`; a structural change can conflict once and is regenerated:
`AConflictedMergeIsRegenerated`) and writes the reason as ONE new file under
`fixtures/claude_md_accepts/`. Until 2026-12-15 it appended the reason to one shared
`accepted` array, and every two branches that touched ANY memory file conflicted exactly
there (E2E-06, measured with `git merge-file`). This drives the real tool on a copy of the
memory, as two branches would, and three-way merges the two snapshots with git.

The changelog follows the same rule: one file per entry under `docs/changelog/`, and
`docs/CLAUDE-CHANGELOG.md` is the frozen archive, pinned byte for byte
(`TheChangelogIsFragments`).
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
_spec = importlib.util.spec_from_file_location('claude_md_snapshot_tool', HERE / 'tools' / 'claude_md_snapshot.py')
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)
fence = tool.fence

CHANGELOG_DIR = REPO / 'docs' / 'changelog'
FROZEN_CHANGELOG = REPO / 'docs' / 'CLAUDE-CHANGELOG.md'
# Its dated stories at the freeze (2026-12-15); a new one is a file under docs/changelog/.
FROZEN_CHANGELOG_STORIES = 123
# The frozen file byte for byte (LF line ends, as a Windows checkout's CRLF reads the same): an edit
# inside a story is caught too, not only a new story (VM-10).
FROZEN_CHANGELOG_SHA256 = '798774489c878ac1357d3931ad6401f2a7d98194ef9d9164f262e9f60d496fe4'
FRAGMENT_NAME = re.compile(r'^(\d{4}-\d{2}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$')


def _copy_memory(dst):
    (dst / '.claude' / 'rules').mkdir(parents=True)
    shutil.copy(REPO / 'CLAUDE.md', dst / 'CLAUDE.md')
    for p in sorted((REPO / '.claude' / 'rules').glob('*.md')):
        shutil.copy(p, dst / '.claude' / 'rules' / p.name)


def _change_last_line(path, text):
    body = path.read_text(encoding='utf-8').rstrip('\n')
    path.write_text(body + text + '\n', encoding='utf-8')


def _run_tool(argv, **paths):
    with contextlib.redirect_stdout(io.StringIO()):
        return tool.main(argv, **paths)


class TwoBranchesMergeCleanly(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.rules = sorted(p.name for p in (REPO / '.claude' / 'rules').glob('*.md'))
        self.assertGreaterEqual(len(self.rules), 2)

    def _branch(self, name, rule, reason):
        """A copy of the memory with one rule file's last line changed, accepted by the tool."""
        root = self.tmp / name
        _copy_memory(root)
        _change_last_line(root / '.claude' / 'rules' / rule, ' Changed on branch %s.' % name)
        snap = root / 'snapshot.json'
        shutil.copy(fence.SNAPSHOT, snap)
        accepts = root / 'accepts'
        self.assertEqual(_run_tool(['--accept', reason], repo=root, snapshot=snap, accepts=accepts), 0)
        return root, snap, accepts

    def test_two_accepts_of_different_files_merge_without_a_conflict(self):
        if shutil.which('git') is None:
            self.skipTest('git merge-file needs git')
        a_root, a_snap, a_acc = self._branch('a', self.rules[0], 'branch A changes %s' % self.rules[0])
        b_root, b_snap, b_acc = self._branch('b', self.rules[-1], 'branch B changes %s' % self.rules[-1])
        base = self.tmp / 'base.json'
        shutil.copy(fence.SNAPSHOT, base)
        merged = subprocess.run(['git', 'merge-file', '-p', str(a_snap), str(base), str(b_snap)],
                                capture_output=True, text=True)
        self.assertEqual(merged.returncode, 0, 'the two snapshots conflict:\n' + merged.stdout[-3000:])

        both = self.tmp / 'both'
        _copy_memory(both)
        for rule, src in ((self.rules[0], a_root), (self.rules[-1], b_root)):
            shutil.copy(src / '.claude' / 'rules' / rule, both / '.claude' / 'rules' / rule)
        root_text, rules = fence.load_memory(both)
        self.assertEqual(json.loads(merged.stdout), {'files': fence.current_snapshot(root_text, rules)})

        names = [p.name for p in a_acc.iterdir()] + [p.name for p in b_acc.iterdir()]
        self.assertEqual(len(names), 2)
        self.assertEqual(len(set(names)), 2, 'two reasons, two distinct files')
        for d in (a_acc, b_acc):
            entry = json.loads(next(d.iterdir()).read_text(encoding='utf-8'))
            self.assertEqual(set(entry), {'date', 'reason', 'changes'})
            self.assertTrue(entry['changes'])

    def test_an_empty_reason_exits_2_and_writes_nothing(self):
        root = self.tmp / 'empty'
        _copy_memory(root)
        _change_last_line(root / '.claude' / 'rules' / self.rules[0], ' Changed.')
        snap = root / 'snapshot.json'
        shutil.copy(fence.SNAPSHOT, snap)
        before = snap.read_bytes()
        accepts = root / 'accepts'
        for argv in (['--accept', ''], ['--accept', '   '], ['--accept']):
            with self.subTest(argv=argv):
                self.assertEqual(_run_tool(argv, repo=root, snapshot=snap, accepts=accepts), 2)
                self.assertEqual(snap.read_bytes(), before)
                self.assertFalse(accepts.exists())

    def test_a_snapshot_still_carrying_the_old_array_moves_its_new_entries_into_files(self):
        """A branch made before the change merges in with an `accepted` array: the tool keeps every
        entry the archive does not hold as a file of its own and drops the array."""
        root = self.tmp / 'old'
        _copy_memory(root)
        _change_last_line(root / '.claude' / 'rules' / self.rules[0], ' Changed.')
        snap = root / 'snapshot.json'
        doc = json.loads(fence.SNAPSHOT.read_text(encoding='utf-8'))
        archived = json.loads(tool.ARCHIVE.read_text(encoding='utf-8'))
        late = {'date': '2026-12-16', 'reason': 'an old branch\'s accept', 'changes': ['x: 1 line(s) changed']}
        doc['accepted'] = archived + [late]
        snap.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        accepts = root / 'accepts'
        self.assertEqual(_run_tool(['--accept', 'now'], repo=root, snapshot=snap, accepts=accepts,
                                   archive=tool.ARCHIVE), 0)
        self.assertEqual(set(json.loads(snap.read_text(encoding='utf-8'))), {'files'})
        entries = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(accepts.iterdir())]
        self.assertEqual(len(entries), 2)
        self.assertIn(late, entries)
        self.assertEqual(sorted(e['reason'] for e in entries), sorted(['an old branch\'s accept', 'now']))


class TheHashesMergeLikeTheText(unittest.TestCase):
    """The shapes in which a hash list that dropped blank lines, or that ended on the file's last
    line, conflicted while the text merged cleanly (verifier V-MEM, VM-3, measured with
    `git merge-file` on real memory edits): two edits one blank line apart, an edit and the heading
    below it, and an append at the end against an edit one or two lines above the end. Each test: a
    base memory whose first rule file ends in the test's tail, accepted; two branches that each edit
    it and accept; their snapshots merged with git both ways. The text of the two edits merges
    cleanly, so the snapshot must too, and must equal the snapshot of the merged memory."""

    def setUp(self):
        if shutil.which('git') is None:
            self.skipTest('git merge-file needs git')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.rule = Path('.claude') / 'rules' / sorted(p.name for p in (REPO / '.claude' / 'rules').glob('*.md'))[0]

    def _accepted_copy(self, name, src, text):
        root = self.tmp / name
        if src is None:
            _copy_memory(root)
            shutil.copy(fence.SNAPSHOT, root / 'snapshot.json')
        else:
            shutil.copytree(src, root)
        (root / self.rule).write_text(text, encoding='utf-8')
        self.assertEqual(_run_tool(['--accept', name], repo=root, snapshot=root / 'snapshot.json',
                                   accepts=self.tmp / (name + '-accepts')), 0)
        return root

    @staticmethod
    def _merge(ours, base, theirs):
        return subprocess.run(['git', 'merge-file', '-p', str(ours), str(base), str(theirs)],
                              capture_output=True, text=True)

    def _assert_merges(self, tail, edit_a, edit_b):
        body = (REPO / self.rule).read_text(encoding='utf-8').rstrip('\n') + '\n\n' + tail
        base = self._accepted_copy('base', None, body)
        a = self._accepted_copy('a', base, edit_a(body))
        b = self._accepted_copy('b', base, edit_b(body))
        text = self._merge(a / self.rule, base / self.rule, b / self.rule)
        self.assertEqual(text.returncode, 0, 'the scenario is wrong: its text conflicts')
        both = self._accepted_copy('both', base, text.stdout)
        expected = json.loads((both / 'snapshot.json').read_text(encoding='utf-8'))
        for ours, theirs in ((a, b), (b, a)):
            merged = self._merge(ours / 'snapshot.json', base / 'snapshot.json', theirs / 'snapshot.json')
            self.assertEqual(merged.returncode, 0, 'the snapshots conflict:\n' + merged.stdout[-3000:])
            self.assertEqual(json.loads(merged.stdout), expected)

    @staticmethod
    def _edit(line):
        return lambda text: text.replace(line + '\n', line + ' Edited.\n', 1)

    @staticmethod
    def _append(text):
        return text + 'Shape: appended at the end.\n'

    def test_two_edits_one_blank_line_apart_merge(self):
        self._assert_merges('Shape: the first paragraph.\n\nShape: the second paragraph.\n\nShape: the end.\n',
                            self._edit('Shape: the first paragraph.'), self._edit('Shape: the second paragraph.'))

    def test_an_edit_and_the_heading_below_it_merge(self):
        self._assert_merges('Shape: the end of a section.\n\n## Shape: a heading\n\nShape: the end.\n',
                            self._edit('Shape: the end of a section.'), self._edit('## Shape: a heading'))

    def test_an_append_and_an_edit_two_lines_above_the_end_merge(self):
        self._assert_merges('Shape: two lines above the end.\n\nShape: the end.\n',
                            self._append, self._edit('Shape: two lines above the end.'))

    def test_an_append_and_an_edit_of_the_second_to_last_line_merge(self):
        self._assert_merges('Shape: the second-to-last line.\nShape: the end.\n',
                            self._append, self._edit('Shape: the second-to-last line.'))


class TheLineHashes(unittest.TestCase):
    """`_rule_lines` itself: one hash per line, the first line and the indentation included (RVM-6:
    a stripped line let an indentation change, which changes a list's nesting, pass unaccepted, and
    an unhashed first line let its edit pass; only the fixture comparison caught either)."""

    def test_every_line_is_hashed_the_first_and_the_blank_ones_included(self):
        for text in ('a\nb\n', 'a\n\nb\n', '\n', 'a', 'first line\n- item\n\n```\ncode\n```\n'):
            with self.subTest(text=text):
                lines = fence._rule_lines(text)
                self.assertEqual(len(lines), text.count('\n') + 1)
                self.assertEqual(lines[0], fence._sha(text.split('\n')[0]))
        self.assertNotEqual(fence._rule_lines('a\nb\n'), fence._rule_lines('c\nb\n'))

    def test_an_indentation_change_changes_the_hashes(self):
        self.assertNotEqual(fence._rule_lines('a\n  - b\n'), fence._rule_lines('a\n- b\n'))
        # Two nesting depths, not only indented against flush: a hash of the indentation's mere
        # presence would let a 2-space list become a 4-space one unaccepted (RV2M survivor).
        self.assertNotEqual(fence._rule_lines('a\n  - b\n'), fence._rule_lines('a\n    - b\n'))
        self.assertNotEqual(fence._rule_lines('a\n\t- b\n'), fence._rule_lines('a\n  - b\n'))
        self.assertNotEqual(fence._rule_lines('a \n'), fence._rule_lines('a\n'))


class AConflictedMergeIsRegenerated(unittest.TestCase):
    """The line hashes merge like the text; the snapshot's JSON STRUCTURE does not always (RVM-1,
    measured with `git merge-file`): an append after a frontmatter list's last glob against an edit
    of the glob before it (JSON's last element carries no comma, so the append rewrites it), or two
    new rule files adjacent in sort order. The snapshot is derived data, like a package lock: the
    tool refuses a conflicted snapshot or memory file with exit 2 and the instruction, and either
    side of the snapshot followed by `--accept` regenerates it from the merged memory."""

    def setUp(self):
        if shutil.which('git') is None:
            self.skipTest('git merge-file needs git')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.rule = Path('.claude') / 'rules' / sorted(p.name for p in (REPO / '.claude' / 'rules').glob('*.md'))[0]

    def _run(self, argv, root):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tool.main(argv, repo=root, snapshot=root / 'snapshot.json', accepts=root / 'accepts')
        return code, out.getvalue() + err.getvalue()

    def _copy(self, name, src=None, text=None):
        root = self.tmp / name
        if src is None:
            _copy_memory(root)
            shutil.copy(fence.SNAPSHOT, root / 'snapshot.json')
        else:
            shutil.copytree(src, root, ignore=shutil.ignore_patterns('accepts'))
        if text is not None:
            (root / self.rule).write_text(text, encoding='utf-8')
            self.assertEqual(self._run(['--accept', name], root)[0], 0)
        return root

    def _assert_refused(self, root, *words):
        before = (root / 'snapshot.json').read_bytes()
        for argv in (['--accept', 'after the merge'], []):
            with self.subTest(argv=argv):
                code, said = self._run(argv, root)
                self.assertEqual(code, 2, said)
                self.assertNotIn('Traceback', said)
                for word in words:
                    self.assertIn(word, said)
                self.assertEqual((root / 'snapshot.json').read_bytes(), before)
                self.assertFalse((root / 'accepts').exists())

    def test_a_frontmatter_list_conflict_is_refused_then_regenerated_from_either_side(self):
        body = (REPO / self.rule).read_text(encoding='utf-8')
        paths_block = body.split('---\n', 2)[1].split('mentions:')[0]
        items = [line for line in paths_block.split('\n') if line.startswith('  - "')]
        self.assertGreaterEqual(len(items), 2)
        second_last, last = items[-2], items[-1]
        base = self._copy('base', text=body)
        a = self._copy('a', base, body.replace(second_last + '\n', second_last[:-1] + '-a"\n', 1))
        b = self._copy('b', base, body.replace(last + '\n', last + '\n  - "appended/by/b.md"\n', 1))
        text = subprocess.run(['git', 'merge-file', '-p', str(a / self.rule), str(base / self.rule),
                               str(b / self.rule)], capture_output=True, text=True)
        self.assertEqual(text.returncode, 0, 'the scenario is wrong: its text conflicts')
        snap = subprocess.run(['git', 'merge-file', '-p', str(a / 'snapshot.json'), str(base / 'snapshot.json'),
                               str(b / 'snapshot.json')], capture_output=True, text=True)
        self.assertEqual(snap.returncode, 1, 'the shape no longer conflicts: the docs that say it can and '
                         'this test change together')
        merged = self._copy('merged', base)
        (merged / self.rule).write_text(text.stdout, encoding='utf-8')
        (merged / 'snapshot.json').write_text(snap.stdout, encoding='utf-8')
        self._assert_refused(merged, 'snapshot.json', 'conflict', '--accept')

        root_text, rules = fence.load_memory(merged)
        expected = {'files': fence.current_snapshot(root_text, rules)}
        for side in (a, b):
            with self.subTest(side=side.name):
                shutil.copy(side / 'snapshot.json', merged / 'snapshot.json')
                self.assertEqual(self._run(['--accept', 'merged'], merged)[0], 0)
                self.assertEqual(json.loads((merged / 'snapshot.json').read_text(encoding='utf-8')), expected)
                shutil.rmtree(merged / 'accepts')

    def test_a_memory_file_with_conflict_markers_is_refused(self):
        root = self._copy('marked')
        path = root / self.rule
        text = path.read_text(encoding='utf-8')
        path.write_text(text + '<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> branch\n', encoding='utf-8')
        self._assert_refused(root, str(self.rule), 'conflict')

    def test_each_conflict_marker_alone_is_refused(self):
        # A half-resolved file keeps only some of git's markers; each one alone, labelled or bare,
        # is a conflict (RV2M survivors: a pattern of one marker kind, or one that needs a label).
        for i, marker in enumerate(('<<<<<<< HEAD', '||||||| base', '>>>>>>> branch', '>>>>>>>', '<<<<<<<')):
            with self.subTest(marker=marker):
                root = self._copy('marker-%d' % i)
                path = root / self.rule
                path.write_text(path.read_text(encoding='utf-8') + 'ours\n%s\n' % marker, encoding='utf-8')
                self._assert_refused(root, str(self.rule), 'conflict')

    def test_markdown_rules_and_longer_runs_are_no_conflict_marker(self):
        # `=======` alone is a Markdown heading underline and git's separator, never refused by itself;
        # a run of eight is no marker git writes.
        for text in ('=======\n', 'Title\n=======\n', '<<<<<<<< x\n', '>>>>>>>>\n', 'a <<<<<<< b\n'):
            with self.subTest(text=text):
                self.assertIsNone(tool.CONFLICT_MARKER.search(text))

    def test_a_snapshot_that_does_not_parse_is_refused(self):
        root = self._copy('broken')
        (root / 'snapshot.json').write_text('{"files": {', encoding='utf-8')
        self._assert_refused(root, 'snapshot.json', '--accept')


class TheChangelogIsFragments(unittest.TestCase):
    def test_the_frozen_changelog_gains_no_story(self):
        stories = re.findall(r'^### ', FROZEN_CHANGELOG.read_text(encoding='utf-8'), re.M)
        self.assertEqual(len(stories), FROZEN_CHANGELOG_STORIES,
                         'docs/CLAUDE-CHANGELOG.md is frozen: a new entry is a file under docs/changelog/')
        self.assertIn('docs/changelog/', FROZEN_CHANGELOG.read_text(encoding='utf-8')[:1500])

    def test_the_frozen_changelog_is_unchanged_byte_for_byte(self):
        digest = hashlib.sha256(FROZEN_CHANGELOG.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        self.assertEqual(digest, FROZEN_CHANGELOG_SHA256,
                         'docs/CLAUDE-CHANGELOG.md is frozen: write the story as a file under docs/changelog/')

    def test_every_fragment_is_named_by_its_date_and_opens_with_it(self):
        files = sorted(CHANGELOG_DIR.glob('*'))
        self.assertTrue(files, 'no changelog fragment')
        for p in files:
            with self.subTest(fragment=p.name):
                if p.name == 'README.md':
                    continue
                m = FRAGMENT_NAME.match(p.name)
                self.assertIsNotNone(m, 'a fragment is docs/changelog/<YYYY-MM-DD>-<slug>.md')
                first = p.read_text(encoding='utf-8').split('\n', 1)[0]
                self.assertRegex(first, r'^# %s — \S' % re.escape(m.group(1)))


if __name__ == '__main__':
    unittest.main()
