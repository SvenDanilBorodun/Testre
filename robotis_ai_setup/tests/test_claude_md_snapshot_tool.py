# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two branches that each accept a memory change merge without a conflict.

`tests/tools/claude_md_snapshot.py --accept "<why>"` keeps the snapshot's per-file line
hashes (every line, blank lines included, so they merge like the text they fence:
`TheHashesMergeLikeTheText`) and writes the reason as ONE new file under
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
