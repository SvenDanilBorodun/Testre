# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The project memory is ONE root file plus path-scoped rule files, and stays whole.

`CLAUDE.md` loads into every session and every subagent; every file under
`.claude/rules/` loads only when a session reads, writes or edits a file its
`paths:` globs match (the root's first paragraph says how). This fence holds:

- the size budgets: the root under ROOT_MAX_CHARS (Claude Code warns from 40,000
  characters per startup file in a 200K-token window), every rule file under
  RULE_MAX_CHARS (a 200K-token session receives only the start of a longer
  on-demand file);
- every rule file has a parseable, non-empty `paths:` list (a rule without one
  loads into EVERY session), every glob matches a tracked file, and no rule
  imports another file with `@path`;
- every rule file is a row of the root's index, and every index row a file;
- every repository file a rule names (a backticked path that resolves to exactly
  one tracked file) is inside that rule's own `paths:` or listed under its
  `mentions:` (a key Claude Code ignores): a rule reaches the code it governs;
- no line twice across the set;
- every line of the frozen pre-split CLAUDE.md (fixtures/claude_md_baseline.json,
  sha256 prefixes) is present exactly once, headings at least once, unless
  fixtures/claude_md_changes.json records why it changed; a recorded line must
  then really be gone.

Deliberately stdlib-only; it reads `git ls-files` when git is there and walks the
tree otherwise.
"""
import functools
import hashlib
import json
import os
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / 'CLAUDE.md'
RULES = REPO / '.claude' / 'rules'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
BASELINE = FIXTURES / 'claude_md_baseline.json'
CHANGES = FIXTURES / 'claude_md_changes.json'

ROOT_MAX_CHARS = 40_000
RULE_MAX_CHARS = 38_000

# A backticked token naming a data file counts as a repository file only when it is
# written from a top-level directory (`meta/info.json` names every dataset, not a fixture).
DATA_EXT = {'json', 'txt', 'lock', 'env', 'yaml', 'yml', 'sha256', 'csv', 'pdf', 'png',
            'jpg', 'html', 'toml', 'cfg'}
TOP_DIRS = ('robotis_ai_setup/', 'physical_ai_tools/', 'open_manipulator/', 'tools/',
            'classroom_kit/', 'native/', '.github/')


def _trivial(line):
    s = line.strip()
    return (not s) or s.startswith('```') or bool(re.match(r'^\|[-| :]+\|$', s))


def _heading(line):
    return bool(re.match(r'^#{1,3} ', line))


def _sha(line):
    return hashlib.sha256(line.encode('utf-8')).hexdigest()[:16]


def _split_rule(path):
    text = path.read_text(encoding='utf-8')
    m = re.match(r'^---\n(.*?)\n---\n', text, re.S)
    if not m:
        return None, None, text
    front = m.group(1)
    return front, _yaml_lists(front), text[m.end():]


def _yaml_lists(front):
    """The two list keys this memory uses, read strictly: `key:` then `  - "glob"` lines."""
    out, key = {}, None
    for line in front.split('\n'):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        km = re.match(r'^([A-Za-z_]+):\s*$', line)
        if km:
            key = km.group(1)
            out[key] = []
            continue
        im = re.match(r'^  - "([^"]+)"$', line)
        if im and key is not None:
            out[key].append(im.group(1))
            continue
        raise AssertionError('unreadable frontmatter line: %r' % line)
    return out


def _brace(p):
    m = re.search(r'\{([^{}]*)\}', p)
    if not m:
        return [p]
    return [x for alt in m.group(1).split(',') for x in _brace(p[:m.start()] + alt + p[m.end():])]


@functools.lru_cache(maxsize=None)
def _glob_regexes(pattern):
    """Claude Code's `paths:` semantics as measured: a pattern without `/` matches a
    name at any depth, `**` crosses directories, `*` and `?` do not, braces expand,
    and a pattern naming a directory covers everything below it."""
    out = []
    for q in _brace(pattern):
        anchored = '/' in q.rstrip('/')
        q = q.lstrip('/')
        r, i = '', 0
        while i < len(q):
            if q.startswith('**/', i):
                r, i = r + '(?:.*/)?', i + 3
            elif q.startswith('**', i):
                r, i = r + '.*', i + 2
            elif q[i] == '*':
                r, i = r + '[^/]*', i + 1
            elif q[i] == '?':
                r, i = r + '[^/]', i + 1
            else:
                r, i = r + re.escape(q[i]), i + 1
        out.append(re.compile(('^' if anchored else r'(?:^|.*/)') + r + r'(?:/.*)?$'))
    return out


def _matches(pattern, path):
    return any(rx.match(path) for rx in _glob_regexes(pattern))


def _tracked_files():
    try:
        out = subprocess.run(['git', 'ls-files'], cwd=REPO, capture_output=True, text=True,
                             check=True).stdout
        files = [f for f in out.split('\n') if f]
        if files:
            return files
    except (OSError, subprocess.CalledProcessError):
        pass
    files = []
    for d, dirs, names in os.walk(REPO):
        dirs[:] = [x for x in dirs if x not in ('.git', 'node_modules', '__pycache__')]
        for n in names:
            files.append(os.path.relpath(os.path.join(d, n), REPO).replace(os.sep, '/'))
    return files


def _named_files(body, suffix_index):
    found = set()
    for tok in re.findall(r'`([^`\n]+)`', body):
        t = re.sub(r'(::.*|\(\)|\s.*)$', '', tok.strip())
        t = t[2:] if t.startswith('./') else t
        if not re.match(r'^[\w./\-]+\.[A-Za-z0-9]+$', t):
            continue
        if t.rsplit('.', 1)[1] in DATA_EXT and not t.startswith(TOP_DIRS):
            continue
        cands = {f for f in suffix_index.get(t, ()) if not f.startswith(('docs/', '.claude/'))
                 and not f.endswith('.md')}
        if len(cands) == 1:
            found |= cands
    return found


class TheMemorySet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = ROOT.read_text(encoding='utf-8')
        cls.rules = {}
        for p in sorted(RULES.glob('*.md')):
            cls.rules[p.name] = _split_rule(p)
        cls.tracked = _tracked_files()
        cls.suffix = {}
        for f in cls.tracked:
            parts = f.split('/')
            for k in range(len(parts)):
                cls.suffix.setdefault('/'.join(parts[k:]), set()).add(f)

    def _bodies(self):
        yield 'CLAUDE.md', self.root
        for name, (_, _, body) in self.rules.items():
            yield '.claude/rules/' + name, body

    def test_there_are_rule_files(self):
        self.assertGreater(len(self.rules), 10)
        self.assertFalse(list(RULES.rglob('*/*.md')), 'rule files live directly in .claude/rules/')

    def test_the_root_stays_small(self):
        self.assertLessEqual(len(self.root), ROOT_MAX_CHARS,
                             'CLAUDE.md is %d characters; move what not every session needs into a rule file'
                             % len(self.root))

    def test_every_rule_file_stays_below_the_on_demand_limit(self):
        for name, (_, _, body) in self.rules.items():
            with self.subTest(rule=name):
                self.assertLessEqual(len(body), RULE_MAX_CHARS, 'split %s' % name)

    def test_every_rule_file_is_path_scoped_and_every_glob_is_alive(self):
        for name, (front, keys, _) in self.rules.items():
            with self.subTest(rule=name):
                self.assertIsNotNone(front, '%s has no frontmatter: it would load into every session' % name)
                self.assertTrue(keys.get('paths'), '%s has no paths: it would load into every session' % name)
                self.assertLessEqual(set(keys), {'paths', 'mentions'})
                for g in keys['paths']:
                    self.assertTrue(any(_matches(g, f) for f in self.tracked),
                                    '%s: the glob %r matches no tracked file' % (name, g))

    def test_no_rule_imports_another_file(self):
        for where, body in self._bodies():
            text = re.sub(r'```.*?```', '', body, flags=re.S)
            text = re.sub(r'`[^`\n]*`', '', text)
            with self.subTest(file=where):
                self.assertIsNone(re.search(r'(?<![\w/.\-])@[\w./~\-]+', text),
                                  'an @path outside a code span is an import')

    def test_the_index_and_the_files_agree(self):
        indexed = set(re.findall(r'^\| `\.claude/rules/([\w.\-]+\.md)` \|', self.root, re.M))
        self.assertEqual(indexed, set(self.rules))

    def test_a_rule_reaches_every_repository_file_it_names(self):
        for name, (_, keys, body) in self.rules.items():
            paths, mentions = keys.get('paths', []), keys.get('mentions', [])
            for f in sorted(_named_files(body, self.suffix)):
                with self.subTest(rule=name, file=f):
                    self.assertTrue(any(_matches(g, f) for g in paths) or f in mentions,
                                    '%s names %s: add it to its paths (or to mentions, if the rule only '
                                    'refers to it)' % (name, f))
            for f in mentions:
                with self.subTest(rule=name, mention=f):
                    self.assertIn(f, self.tracked)
                    self.assertFalse(any(_matches(g, f) for g in paths), 'a mention already in paths')

    def test_no_line_twice(self):
        seen = {}
        for where, body in self._bodies():
            for line in body.split('\n'):
                if _trivial(line) or _heading(line):
                    continue
                with self.subTest(line=line[:70]):
                    self.assertNotIn(line, seen, 'also in %s' % seen.get(line))
                seen[line] = where

    def test_every_frozen_line_is_present_once_or_its_change_is_recorded(self):
        base = json.loads(BASELINE.read_text(encoding='utf-8'))
        changes = json.loads(CHANGES.read_text(encoding='utf-8'))
        counts = {}
        for _, body in self._bodies():
            for line in body.split('\n'):
                if not _trivial(line):
                    h = _sha(line)
                    counts[h] = counts.get(h, 0) + 1
        missing = []
        for h, line_no, heading in base['units']:
            n = counts.get(h, 0)
            if h in changes:
                with self.subTest(recorded_change=line_no):
                    self.assertEqual(n, 0, 'line %d is recorded as changed but is still there; drop its '
                                     'entry from claude_md_changes.json' % line_no)
            elif heading:
                with self.subTest(heading=line_no):
                    self.assertGreaterEqual(n, 1, 'heading of line %d is gone' % line_no)
            elif n != 1:
                missing.append((line_no, h, n))
        self.assertEqual(missing, [], 'frozen lines missing or doubled (line, sha, count). Read one with: %s. '
                         'Restore it, or record the change in claude_md_changes.json as '
                         '"<sha>": {"line": <line>, "kind": "...", "reason": "..."}' % base['how_to_read_a_line'])
        self.assertLessEqual(set(changes), {u[0] for u in base['units']}, 'a change entry names no frozen line')


if __name__ == '__main__':
    unittest.main()
