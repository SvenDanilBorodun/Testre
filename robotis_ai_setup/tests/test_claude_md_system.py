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
- every rule file has frontmatter that YAML parses into a non-empty `paths:` list
  (a rule without one loads into EVERY session; unparseable YAML does the same),
  every glob matches a tracked file and at most GLOB_MAX_FILES of them, and no
  rule imports another file with `@path`;
- every rule file is a row of the root's index, and every index row a file;
- every repository file a rule names (a backticked path, or a `module.symbol`,
  that resolves to one file or a twin pair) is inside that rule's own `paths:` or
  listed under its `mentions:` (a key Claude Code ignores): a rule reaches the code
  it governs;
- no line twice across the set (that every citation resolves is test_claude_md_citations.py's);
- the memory equals fixtures/claude_md_snapshot.json (per file: paths, mentions,
  ordered line hashes), so every change is accepted deliberately with a reason
  (tests/tools/claude_md_snapshot.py --accept), which is a file of its own under
  fixtures/claude_md_accepts/, never an array inside the snapshot (two branches'
  appends to one array conflicted on every merge);
- the recorded proof of the split: every line of the frozen pre-split CLAUDE.md
  (fixtures/claude_md_baseline.json) is in the first snapshot exactly once, unless
  fixtures/claude_md_changes.json records why it changed (with the corrected
  line's hash, which must then be there once).

Reads `git ls-files` when git is there and walks the tree otherwise.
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
SNAPSHOT = FIXTURES / 'claude_md_snapshot.json'
ACCEPTS = FIXTURES / 'claude_md_accepts'
# The `accepted` array as it stood on 2026-12-15 (c89a14b5), moved verbatim: 109 reasons.
ACCEPT_ARCHIVE = ACCEPTS / '0000-archive-to-2026-12-15.json'
ACCEPT_ARCHIVE_ENTRIES = 109
# The archive byte for byte, as the tool writes it (json.dumps(indent=1, ensure_ascii=False) + a
# newline; LF line ends, as a Windows checkout's CRLF reads the same): a rewritten reason is caught
# too, not only a dropped entry (VM-10).
ACCEPT_ARCHIVE_SHA256 = '6ec3888aff9baac635b6d58f28c908ce9dabb811f6089a0e416d8d3e78a5c6b3'
ACCEPT_NAME = re.compile(r'^(\d{4}-\d{2}-\d{2})-[0-9a-f]{8}\.json$')
FIRST_SNAPSHOT = FIXTURES / 'claude_md_snapshot_2026-12-13.json'

ROOT_MAX_CHARS = 40_000
RULE_MAX_CHARS = 38_000
# A glob matching more than this many tracked files scopes nothing (the repository has about 3,100).
GLOB_MAX_FILES = 1_000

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


CODE_EXT = {'py', 'js', 'jsx', 'mjs', 'sh', 'ps1', 'java', 'c', 'h', 'sql', 'iss'}


_DEFS = (
    re.compile(r'^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)', re.M),
    re.compile(r'^\s*class\s+([A-Za-z_]\w*)', re.M),
    re.compile(r'^([A-Z_][A-Z0-9_]+)\s*(?::[^=\n]+)?=', re.M),
    re.compile(r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)', re.M),
    re.compile(r'^\s*export\s+(?:const|let|var|class)\s+([A-Za-z_$][\w$]*)', re.M),
    re.compile(r'^(?:const|let|var)\s+([A-Z_][A-Z0-9_]+)\s*=', re.M),
)
_DEF_EXT = {'py', 'js', 'jsx', 'mjs'}


def _distinctive(name):
    """A name specific enough to point at its definition: snake_case, CamelCase or
    ALL_CAPS, at least five characters, not a dunder."""
    return (len(name) >= 5 and not name.startswith('__')
            and ('_' in name.strip('_') or re.search(r'[a-z][A-Z]', name) or name.isupper()))


def _indexes(tracked):
    """(path suffix -> files, module stem -> files, defined name -> files)."""
    suffix, stem, defs = {}, {}, {}
    for f in tracked:
        if f.startswith(('docs/', '.claude/')) or f.endswith('.md'):
            continue
        parts = f.split('/')
        for k in range(len(parts)):
            suffix.setdefault('/'.join(parts[k:]), set()).add(f)
        base = parts[-1]
        ext = base.rsplit('.', 1)[1] if '.' in base else ''
        if ext in CODE_EXT:
            stem.setdefault(base.rsplit('.', 1)[0], set()).add(f)
        if ext in _DEF_EXT:
            try:
                text = (REPO / f).read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            for rx in _DEFS:
                for name in rx.findall(text):
                    if _distinctive(name):
                        defs.setdefault(name, set()).add(f)
    return suffix, stem, defs


@functools.lru_cache(maxsize=None)
def _mentions_symbol(path, symbol):
    """Whether the tracked file `path` contains `symbol` as a whole word."""
    try:
        text = (REPO / path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    return re.search(r'(?<!\w)%s(?!\w)' % re.escape(symbol), text) is not None


def _named_files(body, indexes):
    """Every tracked file a rule names: a backticked path (`dir/file.py`, `file.py`,
    `file.py::symbol`), a module-qualified symbol (`module.symbol`, only where the
    symbol occurs in the module: Vite's `build.outDir` names no `build.py`), or a
    distinctive name (`_fixture_guard`, `RunSession`, `MAX_LOOP_ITERATIONS`) defined
    in the code, each resolving to one file or a twin pair (two files of one name,
    e.g. the GUI's and the Pi's `config_generator.py`)."""
    suffix, stem, defs = indexes
    found = set()
    for tok in re.findall(r'`([^`\n]+)`', body):
        raw = tok.strip()
        t = re.sub(r'(::.*|\(\)|\s.*)$', '', raw)
        t = t[2:] if t.startswith('./') else t
        cands = set()
        if re.match(r'^[\w./\-]+\.[A-Za-z0-9]+$', t) and (
                t.rsplit('.', 1)[1] not in DATA_EXT or t.startswith(TOP_DIRS)):
            cands = suffix.get(t, set())
        if not cands:
            m = re.match(r'^([A-Za-z_]\w*)\.([A-Za-z_]\w*)', raw)
            if m:
                cands = {f for f in stem.get(m.group(1), set()) if _mentions_symbol(f, m.group(2))}
        if 1 <= len(cands) <= 2:
            found |= cands
        for name in re.findall(r'(?<![\w.])([A-Za-z_]\w*)', re.sub(r'^[\w./\-]+\.[A-Za-z0-9]+(?!\w)(::)?', '', raw)):
            d = defs.get(name, ())
            if 1 <= len(d) <= 2:
                found |= set(d)
    return found


def _rule_lines(body):
    """The hash of EVERY line, blank lines and fences included, one JSON line each, so a line
    edit merges like the text it fences: a text line and its hash change together, and the file's
    last element is the hash of the empty string after its final newline, which an append never
    rewrites (JSON's comma-less last element mirrors the text's last line). A list of the
    non-trivial lines alone made two edits one blank line apart adjacent, and ended on the file's
    last real line, so both conflicted where the text merged cleanly (VM-3). The snapshot's JSON
    structure around the lines can still conflict once where the text merges (a frontmatter list's
    last glob, two adjacent new rule files: RVM-1); the tool's `--accept` then regenerates it."""
    return [_sha(line) for line in body.split('\n')]


def current_snapshot(root_text, rules):
    """What the snapshot fixture records: per file its paths, mentions and the ordered
    hashes of every line."""
    files = {'CLAUDE.md': {'lines': _rule_lines(root_text)}}
    for name, (_, keys, body) in sorted(rules.items()):
        files['.claude/rules/' + name] = {'paths': keys.get('paths', []), 'mentions': keys.get('mentions', []),
                                          'lines': _rule_lines(body)}
    return files


def load_memory(repo=REPO):
    root_text = (repo / 'CLAUDE.md').read_text(encoding='utf-8')
    rules = {p.name: _split_rule(p) for p in sorted((repo / '.claude' / 'rules').glob('*.md'))}
    return root_text, rules


class TheMemorySet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root, cls.rules = load_memory()
        cls.tracked = _tracked_files()
        cls.indexes = _indexes(cls.tracked)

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

    def test_every_rule_file_is_path_scoped_and_every_glob_is_alive_and_narrow(self):
        for name, (front, keys, _) in self.rules.items():
            with self.subTest(rule=name):
                self.assertIsNotNone(front, '%s has no frontmatter: it would load into every session' % name)
                # Claude Code loads a rule whose YAML does not parse as if it had no paths: at launch.
                import yaml  # CI's python-tests installs pyyaml; imported here so the accept tool needs none
                parsed = yaml.safe_load(front)
                self.assertIsInstance(parsed, dict)
                self.assertEqual(parsed, keys, 'the strict reader and YAML disagree')
                self.assertTrue(keys.get('paths'), '%s has no paths: it would load into every session' % name)
                self.assertLessEqual(set(keys), {'paths', 'mentions'})
                for g in keys['paths']:
                    hits = sum(1 for f in self.tracked if _matches(g, f))
                    self.assertGreater(hits, 0, '%s: the glob %r matches no tracked file' % (name, g))
                    self.assertLessEqual(hits, GLOB_MAX_FILES,
                                         '%s: the glob %r matches %d files; scope it to the code the rule '
                                         'governs' % (name, g, hits))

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

    def test_a_module_symbol_names_a_file_only_where_the_symbol_occurs(self):
        """`build.outDir='build'` is Vite's option and `robot.keyMismatch` a React text key: neither names
        the build scripts or the code runner's `robot.py`; `scene_fixture.HANDHELD_BOARD` does name its file."""
        scene_fixture = 'physical_ai_tools/physical_ai_server/physical_ai_server/workflow/scene_fixture.py'
        self.assertIn(scene_fixture, _named_files('`scene_fixture.HANDHELD_BOARD`', self.indexes))
        for token in ("`build.outDir='build'`", '`robot.keyMismatch`'):
            with self.subTest(token=token):
                named = _named_files(token, self.indexes)
                self.assertFalse({f for f in named if f.rsplit('/', 1)[-1].startswith(('build.', 'robot.'))},
                                 named)

    def test_a_symbol_with_an_underscore_is_read_whole(self):
        """`dataset_sync.SYNC_STATE` was cut at its underscore, and the rest named a file that has a `_STATE`."""
        suffix, stem, defs = self.indexes
        rest = {**defs, '_STATE': {'another/file.py'}}
        self.assertNotIn('another/file.py', _named_files('`dataset_sync.SYNC_STATE`', (suffix, stem, rest)))
        self.assertIn('another/file.py', _named_files('`_STATE`', (suffix, stem, rest)))

    def test_a_rule_reaches_every_repository_file_it_names(self):
        for name, (_, keys, body) in self.rules.items():
            paths, mentions = keys.get('paths', []), keys.get('mentions', [])
            for f in sorted(_named_files(body, self.indexes)):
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

    def test_the_memory_equals_its_reviewed_snapshot(self):
        """Every change to the memory (a line, its file, a glob) is a deliberate, reviewed act:
        accept it with `python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "<why>"`."""
        snap = json.loads(SNAPSHOT.read_text(encoding='utf-8'))['files']
        cur = current_snapshot(self.root, self.rules)
        problems = describe_difference(snap, cur)
        self.assertEqual(problems, [], 'the memory differs from fixtures/claude_md_snapshot.json:\n  '
                         + '\n  '.join(problems[:40]) + '\nIf the change is intended, run: python3 '
                         'robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "<why>"')


class TheReasonsAreFiles(unittest.TestCase):
    """Every accepted change keeps its reason in review, and no reason is a shared append point."""

    @staticmethod
    def _valid(entry):
        return (isinstance(entry, dict) and set(entry) == {'date', 'reason', 'changes'}
                and isinstance(entry['reason'], str) and entry['reason'].strip() != ''
                and isinstance(entry['changes'], list) and all(isinstance(c, str) for c in entry['changes'])
                and re.match(r'^\d{4}-\d{2}-\d{2}$', str(entry['date'])) is not None)

    def test_the_snapshot_holds_the_hashes_and_nothing_else(self):
        self.assertEqual(set(json.loads(SNAPSHOT.read_text(encoding='utf-8'))), {'files'},
                         'a reason is a file under fixtures/claude_md_accepts/, never a key of the snapshot')

    def test_the_archive_is_the_array_it_replaced(self):
        archived = json.loads(ACCEPT_ARCHIVE.read_text(encoding='utf-8'))
        self.assertEqual(len(archived), ACCEPT_ARCHIVE_ENTRIES)
        self.assertEqual([e for e in archived if not self._valid(e)], [])
        digest = hashlib.sha256(ACCEPT_ARCHIVE.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        self.assertEqual(digest, ACCEPT_ARCHIVE_SHA256, 'the archive is frozen: a new reason is a file of its own')

    def test_every_accept_file_records_a_reason(self):
        names = sorted(p.name for p in ACCEPTS.iterdir())
        self.assertIn(ACCEPT_ARCHIVE.name, names)
        for name in names:
            if name == ACCEPT_ARCHIVE.name:
                continue
            with self.subTest(accept=name):
                m = ACCEPT_NAME.match(name)
                self.assertIsNotNone(m, 'an accept is <YYYY-MM-DD>-<8 hex>.json')
                entry = json.loads((ACCEPTS / name).read_text(encoding='utf-8'))
                self.assertTrue(self._valid(entry), entry)
                self.assertEqual(entry['date'], m.group(1))


class TheSplitLostNothing(unittest.TestCase):
    """The recorded proof of 2026-12-13: the frozen pre-split file (commit 5b855ba9) against
    the first snapshot of the split memory. Fixtures only, so it never decays."""

    def test_every_frozen_line_is_in_the_first_snapshot_once_or_its_change_is_recorded(self):
        base = json.loads(BASELINE.read_text(encoding='utf-8'))
        changes = json.loads(CHANGES.read_text(encoding='utf-8'))
        first = json.loads(FIRST_SNAPSHOT.read_text(encoding='utf-8'))['files']
        counts = {}
        for f in first.values():
            for h in f['lines']:
                counts[h] = counts.get(h, 0) + 1
        bad = []
        for h, line_no, heading in base['units']:
            n = counts.get(h, 0)
            if h in changes:
                if n != 0:
                    bad.append((line_no, 'recorded as changed but still present', n))
                now = changes[h].get('now')
                if now is not None and counts.get(now, 0) != 1:
                    bad.append((line_no, 'its corrected text is not present exactly once', counts.get(now, 0)))
            elif heading:
                if n < 1:
                    bad.append((line_no, 'heading gone', n))
            elif n != 1:
                bad.append((line_no, 'missing or doubled', n))
        self.assertEqual(bad, [], base['how_to_read_a_line'])
        self.assertLessEqual(set(changes), {u[0] for u in base['units']}, 'a change entry names no frozen line')

    def test_the_first_snapshot_is_where_the_reviewed_one_started(self):
        first = json.loads(FIRST_SNAPSHOT.read_text(encoding='utf-8'))
        self.assertEqual(first.get('commit_of_frozen_file'), '5b855ba9')


def describe_difference(snap, cur):
    out = []
    for f in sorted(set(snap) | set(cur)):
        if f not in cur:
            out.append('%s: file removed' % f)
            continue
        if f not in snap:
            out.append('%s: new file' % f)
            continue
        a, b = snap[f], cur[f]
        for key in ('paths', 'mentions'):
            gone = [g for g in a.get(key, []) if g not in b.get(key, [])]
            new = [g for g in b.get(key, []) if g not in a.get(key, [])]
            if gone:
                out.append('%s: %s removed %s' % (f, key, gone))
            if new:
                out.append('%s: %s added %s' % (f, key, new))
        if a['lines'] != b['lines']:
            sa, sb = set(a['lines']), set(b['lines'])
            out.append('%s: %d line(s) removed or changed, %d added or changed%s (see git diff)'
                       % (f, len(sa - sb), len(sb - sa), ', order changed' if sa == sb else ''))
    return out


if __name__ == '__main__':
    unittest.main()
