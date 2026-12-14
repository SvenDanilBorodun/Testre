# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every citation in the project memory (CLAUDE.md + .claude/rules/*.md) resolves.

The memory set fence (test_claude_md_system.py) holds the files a rule names to its
`paths:`; it silently skips a citation that names nothing. This fence reads every
backticked span (and every path-shaped word of a fenced block) and holds each form
to the code:

- `path`: a tracked file or directory (a path suffix, a module path without its
  extension, or a file name a tracked name ends in: `ros2_control.xacro`); any
  slash-separated word is a path, so `datasetEditorX/hooks/useEpisodePlayer` fails;
- `path pattern` (`*`, `<x>`, `{x}`, `NNN`, `…`): matches a tracked path; a pattern of
  anything but a source file may instead have each literal fragment named in the code
  (a run-time file such as `<name>.sync.json`);
- `artifact` (a json, yaml, log, … file name): tracked, or named in the code;
- `file::symbol` (`gui_app.py::_on_cameras_changed`, `file.py::Class.method`,
  `ci.yml::react-tests`, `features/piAuth::piLoginOf`, `.iss::IsRebootRequired`,
  `WorkshopPage::runSave`), `module.symbol` (a code file's stem) and `Class.member`
  (a class or component, a ROS interface): DEFINED there. Python is read with `ast`: a
  def or class at any depth, an assignment in a module or class body, `self.x =` in a
  method, `getattr(self, 'x'` (an attribute the node injects); an import is no
  definition, so a name cited at a module that only imports it fails. JS/JSX, Java,
  shell, PowerShell, Inno Setup, C, SQL, workflow YAML and .msg/.srv by their
  declaration forms. A module-shaped span the code spells as another object's member
  or as a string key (`auth.admin.create_user`, `robot.keyMismatch`) is that object path;
- `object.path` (`taskStatus.robotProfile`): every part is a word of the code;
- `name` (an identifier, a call `f(…)`, `NAME[…]`, `NAME=value`, `$NAME`): a word of
  the code, or for ALL_CAPS the tail of one (`EDUBOTICS_FEETECH_*`'s `JOINT_SIGNS`);
  `name pattern` (`ARM_*`, `…_DE`): some word of the code matches;
- `HTTP route` (`POST /trainings/start`): a server in the code declares that method on
  that route, segment by segment (Index.serves);
- `route/topic` (`/edubotics/activation_state`), `ROS type` (`std_msgs/String`),
  `alternatives` (`DOCKERHUB_USERNAME/TOKEN`), `tag` (`<Icon name>`), `literal` (a flag,
  a CSS class, a header, a decorator, a package, `a|b`): named in the code, a route as a
  whole (never as the prefix of a longer one).

A span with whitespace (a command, a snippet, prose) is read only for its callee, its
route and its path-shaped words. „The code" is every tracked text file outside
`docs/`, `.claude/`, Markdown and this fence's own files, read without its comments
(strip_comments; Python: every comment; other languages: whole-line comments), so neither
the memory, its exemptions nor a comment that still echoes a renamed name proves a
citation. Stated limits: a docstring is a string, not a comment, so a name spelled only in
a Python docstring still counts, and so does one in a comment that follows code on its line
outside Python.

A citation that legitimately resolves to nothing (a deleted file the memory names AS
deleted, a dependency's function, a run-time file, a module-shaped SQL column) is an
entry of fixtures/claude_md_citation_exemptions.json: its file, the exact span, how
often that file cites it, a kind (KINDS) and a reason. An entry fails when it is no
longer needed (the citation resolves now: a deleted thing came back, or the code caught
up), when the span's count in that file changed (a new use must be reviewed too), or
when an `elsewhere` entry's words left the code.
"""
import ast
import collections
import functools
import importlib.util
import io
import json
import re
import tokenize
import unittest
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('claude_md_fence', HERE / 'test_claude_md_system.py')
fence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fence)

EXEMPTIONS = fence.FIXTURES / 'claude_md_citation_exemptions.json'
FENCE_FILES = ('robotis_ai_setup/tests/test_claude_md_system.py', 'robotis_ai_setup/tests/test_claude_md_citations.py',
               'robotis_ai_setup/tests/tools/claude_md_snapshot.py')
KINDS = {
    'absent': 'the memory says it does not exist (deleted, never made, refused); it must stay absent',
    'external': "a dependency's, the platform's or a tool's name, not this repository's",
    'not-tracked': 'exists outside git by design: generated, build output, gitignored, run time, a student file',
    'placeholder': 'a placeholder or an example spelling, not a name (`XXXX-XXXX`)',
    'elsewhere': 'real, but not where its shape points (a SQL column of Supabase, a library option, an attribute '
                 'set from outside its class); its words must stay in the code',
}
# Per form, at least this many citations: a reader that goes blind fails here, not silently.
FLOORS = {'path': 900, 'name': 3500, 'file::symbol': 200, 'module.symbol': 200, 'Class.member': 60,
          'route/topic': 150, 'HTTP route': 35, 'literal': 300, 'object.path': 200, 'artifact': 50,
          'path pattern': 30, 'name pattern': 30, 'alternatives': 10, 'tag': 20, 'ROS type': 3}

SOURCE_EXT = {'py', 'js', 'jsx', 'mjs', 'cjs', 'ts', 'tsx', 'sh', 'ps1', 'java', 'c', 'h', 'cpp', 'hpp', 'sql', 'iss',
              'srv', 'msg', 'xacro', 'urdf', 'css', 'html', 'md', 'yml', 'service'}
ARTIFACT_EXT = {'json', 'yaml', 'txt', 'log', 'lock', 'env', 'sha256', 'csv', 'pdf', 'png', 'jpg', 'toml', 'cfg', 'tmp',
                'gz', 'pth', 'so', 'step', 'mp4', 'parquet', 'safetensors', 'exe', 'vhdx', 'stl', 'webp', 'svg', 'ini'}
WILD = re.compile(r'<[^<>]*>|\{[^{}]*\}|\*+|(?<![A-Za-z])N{3}(?![A-Za-z])|…')
IDENT = re.compile(r'[A-Za-z_]\w*')
ROS_TYPE = re.compile(r'([a-z][a-z0-9_]*_(?:msgs|srvs|interfaces))/([A-Z]\w*)')
HTTP = re.compile(r'(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(\S+)')
NOT_CODE = re.compile(r'%\w+%.*|[A-Z]:\\.*|HK(?:CU|LM)\\.*|\{app\}.*|~\\.*|[\d\W_]*|[0-9a-f]{6,}…?|#[0-9A-Fa-f]{3,8}')


def _ext(path):
    base = path.rstrip('/').rsplit('/', 1)[-1]
    return base.rsplit('.', 1)[1] if '.' in base.lstrip('.') else ''


_JS = (r'\bfunction\*?\s+{n}(?![\w$])', r'\b(?:const|let|var|class)\s+{n}(?![\w$])',
       r'^\s*(?:static\s+|async\s+|get\s+|set\s+)*{n}\s*\([^)\n]*\)\s*\{{', r'^\s*{n}\s*[:=](?!=)',
       r'^\s*[\'"]{n}[\'"]\s*:', r'\bexport\s*\{{[^}}]*(?<![\w$]){n}(?![\w$])',
       r'\b(?:const|let|var)\s*[\[{{][^=;]*(?<![\w$]){n}(?![\w$])[^=;]*[\]}}]\s*=', r'\.{n}\s*=(?!=)')
_C = (r'^\w[\w\s*]*\b{n}\s*\(', r'#define\s+{n}\b')
_IDL = (r'^\s*[\w/]+(?:\[[^\]\n]*\])?\s+{n}\b',)  # a ROS interface field or constant: `string robot_profile`
# How each language declares a name; `{n}` is the escaped name. Python is read with ast instead.
DEFINERS = {
    'py': (), 'js': _JS, 'jsx': _JS, 'mjs': _JS, 'cjs': _JS, 'c': _C, 'h': _C, 'msg': _IDL, 'srv': _IDL, 'action': _IDL,
    'java': (r'^\s*(?:(?:public|private|protected|static|final|abstract|synchronized)\s+)*[\w<>\[\], .]+\s+{n}\s*[(=;]',
             r'\b(?:class|interface|enum)\s+{n}\b'),
    'sh': (r'^\s*(?:function\s+)?{n}\s*\(\)', r'^\s*(?:export\s+|local\s+|readonly\s+)?{n}\s*=(?!=)'),
    'ps1': (r'(?i)^\s*function\s+{n}\b', r'(?i)^\s*\${n}\s*='),
    'iss': (r'(?i)^\s*(?:function|procedure)\s+{n}\b',),
    'yml': (r'^  {n}:\s*$', r'^\s*-?\s*id:\s*{n}\s*$'),
    'sql': (r'(?i)create\s+(?:or\s+replace\s+)?(?:function|table|view|trigger|policy|type)\s+'
            r'(?:if\s+not\s+exists\s+)?(?:public\.)?"?{n}"?\b',),
}


def _python_definitions(tree):
    """(every name the module defines, {class: its members}): a def or class at any depth,
    an assignment in a module or class body (never a function's locals), and `self.x`/`cls.x`
    assigned anywhere inside a class's methods. An import defines nothing."""
    names, members = set(), collections.defaultdict(set)

    def bound(target):
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, (ast.Tuple, ast.List)):
            for e in target.elts:
                yield from bound(e)
        elif isinstance(target, ast.Starred):
            yield from bound(target.value)

    def block(stmts, cls, owner, in_func):
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(s.name)
                if cls:
                    members[cls].add(s.name)
                if isinstance(s, ast.ClassDef):
                    block(s.body, s.name, None, False)
                else:
                    block(s.body, None, cls or owner, True)
                continue
            targets = s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(
                s, (ast.AnnAssign, ast.AugAssign)) else []
            for t in targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id in ('self', 'cls'):
                    if owner:
                        names.add(t.attr)
                        members[owner].add(t.attr)
                elif not in_func:
                    for n in bound(t):
                        names.add(n)
                        if cls:
                            members[cls].add(n)
            for field in ('body', 'orelse', 'finalbody'):
                sub = getattr(s, field, None)
                if isinstance(sub, list) and sub and isinstance(sub[0], ast.stmt):
                    block(sub, cls, owner, in_func)
            for h in getattr(s, 'handlers', ()) or ():
                block(h.body, cls, owner, in_func)
            for c in getattr(s, 'cases', ()) or ():
                block(c.body, cls, owner, in_func)
    block(tree.body, None, None, False)
    return names, members


_C_LIKE = {'js', 'jsx', 'mjs', 'cjs', 'ts', 'tsx', 'java', 'c', 'h', 'cpp', 'hpp', 'css'}
# Whole-line comments only, so a marker inside a string (`'src/**/*.css'`, a regex literal) is never
# taken for one: a `//` line, and a `/* */` (or JSX `{/* */}`) block that opens a line.
_C_COMMENTS = r'(?m)^[ \t]*(?://.*$|\{?/\*[\s\S]*?\*/)'


def _blank(text):
    return '\n' * text.count('\n')


def _blank_all(pattern, text):
    return re.sub(pattern, lambda m: _blank(m.group(0)), text)


def _strip_python(text):
    """Python's COMMENT tokens removed; a file tokenize refuses loses its whole-line `#` comments."""
    try:
        spans = [(t.start, t.end) for t in tokenize.generate_tokens(io.StringIO(text).readline)
                 if t.type == tokenize.COMMENT]
    except (tokenize.TokenError, SyntaxError):
        return _blank_all(r'(?m)^[ \t]*#.*$', text)
    lines = text.split('\n')  # as tokenize counts rows: never at U+2028 or a form feed
    for (row, col), (_, end) in spans:
        line = lines[row - 1]
        lines[row - 1] = line[:col] + line[end:]
    return '\n'.join(lines)


def strip_comments(path, text):
    """`text` with its comments removed (their newlines kept, so a line's number and a `^`
    anchor stay true): a code comment names nothing, it only echoes. Python by its COMMENT tokens;
    C-like languages their whole-line `//` and line-opening `/* */`; SQL whole-line `--` and
    `/* */`; XML `<!-- -->`; PowerShell `<# #>` and whole-line `#`; Inno Setup whole-line `;`
    and `//`; JSON nothing; everything else (shell, YAML, Dockerfile, ROS interfaces)
    whole-line `#`. A comment that follows code on its line stays (a string can hold its marker)."""
    ext = _ext(path)
    if ext == 'py':
        return _strip_python(text)
    if ext in _C_LIKE:
        return _blank_all(_C_COMMENTS, text)
    if ext == 'sql':
        return _blank_all(r'(?m)^[ \t]*(?:--.*$|/\*[\s\S]*?\*/)', text)
    if ext in ('xml', 'xacro', 'urdf', 'html', 'launch', 'svg'):
        return _blank_all(r'<!--[\s\S]*?-->', text)
    if ext == 'ps1':
        return _blank_all(r'(?m)^[ \t]*#.*$', _blank_all(r'<#[\s\S]*?#>', text))
    if ext == 'iss':
        return _blank_all(r'(?m)^[ \t]*(?:;|//).*$', text)
    if ext == 'json':
        return text
    return _blank_all(r'(?m)^[ \t]*#.*$', text)


class Index:
    """What a citation resolves against: the tracked paths, and the code."""

    def __init__(self, repo, tracked):
        self.repo = repo
        self.files = set(tracked)
        self.dirs = {'/'.join(f.split('/')[:k]) for f in tracked for k in range(1, f.count('/') + 1)}
        self.dirnames = {d.rsplit('/', 1)[-1] for d in self.dirs}
        self.suffix = collections.defaultdict(set)
        for p in self.files | self.dirs:
            parts = p.split('/')
            for k in range(len(parts)):
                self.suffix['/'.join(parts[k:])].add(p)
        self.dotted_tail = collections.defaultdict(set)  # `ros2_control.xacro` -> `omx_f.ros2_control.xacro`
        for f in self.files:
            base = f.rsplit('/', 1)[-1]
            for k in range(1, base.count('.')):
                self.dotted_tail[base.split('.', k)[k]].add(f)
        self.texts = {}
        for f in sorted(self.files):
            if f.startswith(('docs/', '.claude/', 'robotis_ai_setup/tests/fixtures/claude_md_')) \
                    or f.endswith(('.md', '.rst')) or f in FENCE_FILES:
                continue
            try:
                raw = (repo / f).read_bytes()
            except OSError:
                continue
            if b'\0' not in raw[:8000]:
                self.texts[f] = strip_comments(f, raw.decode('utf-8', 'replace'))
        self.stems = collections.defaultdict(set)
        for f in self.texts:
            if _ext(f) in DEFINERS:
                parts = f.rsplit('.', 1)[0].split('/')
                for k in range(len(parts)):
                    self.stems['/'.join(parts[k:])].add(f)
        text = '\n'.join(self.texts.values())
        self.words = set(IDENT.findall(text))
        self.blob = text.encode('utf-8')  # one byte per ASCII character: a 4-byte str scans 4x the memory
        for f in self.files:  # a name that is part of a file name (a migration's, a test's)
            for seg in re.findall(r'[A-Za-z0-9_]+', f):
                parts = [x for x in seg.split('_') if x]
                self.words.update('_'.join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1))
        self.tails = {w[i:] for w in self.words if w.isupper() for i in range(1, len(w)) if w[i] == '_'}
        self.classes = collections.defaultdict(set)
        for f, text in self.texts.items():
            if _ext(f) in ('py', 'java'):
                rx = r'^\s*(?:(?:public|final|abstract)\s+)*class\s+([A-Za-z_]\w*)'
            elif _ext(f) in ('js', 'jsx', 'mjs', 'cjs'):
                rx = r'^(?:export\s+)?(?:default\s+)?(?:class|function|const|let)\s+([A-Z][\w$]*)'
            elif _ext(f) in ('msg', 'srv', 'action'):  # a ROS interface is the type its file is named after
                self.classes[f.rsplit('/', 1)[-1].rsplit('.', 1)[0]].add(f)
                continue
            else:
                continue
            for n in re.findall(rx, text, re.M):
                self.classes[n].add(f)
        self._python = {}

    def path(self, p):
        """The tracked files or directories `p` names."""
        p = p.strip('/')
        out = self.suffix.get(p, set())
        if not out and '/' not in p:
            out = self.dotted_tail.get(p, set())
        return out

    def glob(self, p):
        """Whether a tracked path ends in `p`, `**` crossing directories and any other wildcard not."""
        p = WILD.sub(lambda m: '\x01' if m.group(0) == '**' else '\x00', p.strip('/'))
        rx = re.escape(p).replace('\x01/', '(?:.*/)?').replace('\x01', '.*').replace('\x00', '[^/]*')
        rx = re.compile(r'(?:^|/)' + rx + '$')
        return any(rx.search(x) for x in self.files | self.dirs)

    def module(self, ref):
        """The code files a module reference names: a path, a path without its extension, a
        directory (the code files directly in it) or `.ext` (every code file with it)."""
        ref = ref[2:] if ref.startswith('./') else ref
        if re.fullmatch(r'\.\w+', ref):
            return {f for f in self.texts if f.endswith(ref)}
        out = {f for f in self.suffix.get(ref, ()) if f in self.texts} if _ext(ref) else set()
        if not out:
            out = set(self.stems.get(ref, ()))
        if not out:
            for d in self.suffix.get(ref.rstrip('/'), ()):
                if d in self.dirs:
                    out |= {f for f in self.texts if f.rsplit('/', 1)[0] == d and _ext(f) in DEFINERS}
        return out

    @functools.lru_cache(maxsize=None)
    def literal(self, s):
        """Whether every literal fragment of `s` (between its wildcards) occurs in the code."""
        frags = [x.strip('/') for x in WILD.split(s) if re.search(r'\w', x)]
        return bool(frags) and all(x.encode('utf-8') in self.blob for x in frags)

    @functools.lru_cache(maxsize=None)
    def route(self, r):
        """Whether the code names route `r` whole (`/me` is neither `/media` nor `/me/export`);
        with wildcards, every literal part of it."""
        frags = [x for x in WILD.split(r) if re.search(r'\w', x)]
        if len(frags) > 1 or WILD.search(r):
            return bool(frags) and all(self.named(x) for x in frags)
        needle = r.encode('utf-8')
        at = self.blob.find(needle)
        while at >= 0:
            if not re.match(rb'[\w\-/]', self.blob[at + len(needle):at + len(needle) + 1]):
                return True
            at = self.blob.find(needle, at + 1)
        return False

    @functools.cached_property
    def served(self):
        """Every (METHOD, route, behind nginx) a server in the code declares: a FastAPI decorator
        under its file's `APIRouter(prefix=…)` (a path constant read by its name), a `path == '/x'`
        in an http.server `do_METHOD`, and a `("METHOD", "/x"` pair (the rate limiter's pinned
        rules). Only an http.server route is behind nginx: the configs' `location`s proxy to the
        robot side (the Pi agent at `/api/system/`), never to the cloud API. Tests and fakes serve
        nothing."""
        texts = {f: t for f, t in self.texts.items() if _ext(f) == 'py'
                 and not re.search(r'(?:^|/)(?:tests?/|test_|fake_)', f)}
        consts = dict(m for t in texts.values()
                      for m in re.findall(r'^([A-Z_][A-Z0-9_]*)\s*(?::[^=\n]+)?=\s*[\'"](/[^\'"]*)[\'"]', t, re.M))
        out = set()
        for t in texts.values():
            prefix = re.search(r'APIRouter\([^)]*prefix\s*=\s*[\'"]([^\'"]*)[\'"]', t)
            for method, path, const in re.findall(
                    r'@\w+\.(get|post|put|patch|delete|head|options)\(\s*(?:[\'"]([^\'"]*)[\'"]|(?:\w+\.)*(\w+))', t):
                route = (prefix.group(1) if prefix else '') + (consts.get(const, '?') if const else path)
                out.add((method.upper(), route, False))
            out.update((m, r, False) for m, r in
                       re.findall(r'\(\s*[\'"](GET|POST|PUT|PATCH|DELETE)[\'"]\s*,\s*[\'"](/[^\'"]*)[\'"]', t))
            for handler in re.split(r'\n[ \t]*def (?=do_[A-Z]+\b)', t)[1:]:
                method = handler[3:handler.index('(')]
                for eq, group in re.findall(r'path\s*(?:==\s*[\'"](/[^\'"]*)[\'"]|in\s*\(([^)]*)\))', handler):
                    out.update((method, r, True) for r in ([eq] if eq else re.findall(r'[\'"](/[^\'"]*)[\'"]', group)))
        return out

    @functools.cached_property
    def locations(self):
        """The prefix `location`s of the nginx configs (`/api/system/`)."""
        return {loc for f, t in self.texts.items() if 'nginx' in f
                for loc in re.findall(r'^[ \t]*location[ \t]+(/[^\s{]*/)[ \t]*\{', t, re.M)}

    def serves(self, method, route):
        """Whether a server declares `METHOD route`, segment by segment. A route the servers spell
        literally (`/trainings/worker`) answers only its own methods; only where none does may a
        server's `{param}` take the memory's segment, a `{param}` or a value the code spells as a
        string literal (`ACTIONS`' "ckpt-done"). A leading `…` or `<x>` names the route by its tail;
        an nginx `location /x/` written in front is the proxy's, and reaches only a route behind
        nginx (`/api/system/…` the Pi agent)."""
        tail = route.startswith(('…', '<x>'))
        want = [x for x in re.sub(r'^(?:…|<x>)+', '', route).split('/') if x]
        exact, loose = set(), set()
        for m, served, behind_nginx in self.served:
            have = [x for x in served.split('/') if x]
            mine = want
            if tail:
                have = have[len(have) - len(want):]
            elif behind_nginx and len(want) > len(have) and \
                    '/%s/' % '/'.join(want[:len(want) - len(have)]) in self.locations:
                mine = want[len(want) - len(have):]
            if not mine or len(mine) != len(have):
                continue
            if all(a == b or a.startswith('{') and b.startswith('{') for a, b in zip(mine, have)):
                exact.add(m)
            elif all(a == b or b.startswith('{') and (a.startswith('{') or self.named('"%s"' % a)
                                                       or self.named("'%s'" % a)) for a, b in zip(mine, have)):
                loose.add(m)
        return method in (exact or loose)

    @functools.lru_cache(maxsize=None)
    def named(self, s):
        return s.encode('utf-8') in self.blob

    @functools.lru_cache(maxsize=None)
    def attribute(self, dotted):
        """Whether the code spells `dotted` after a `.` or a quote: a member of another object, a key."""
        needle = dotted.encode('utf-8')
        at = self.blob.find(needle)
        while at >= 0:
            if at and self.blob[at - 1:at] in (b'.', b"'", b'"') \
                    and not re.match(rb'[\w$]', self.blob[at + len(needle):at + len(needle) + 1]):
                return True
            at = self.blob.find(needle, at + 1)
        return False

    def word(self, w):
        return w in self.words or (w.isupper() and '_' + w.lstrip('_') in self.tails)

    @functools.lru_cache(maxsize=None)
    def word_pattern(self, p):
        """Whether a word of the code matches `p`, its wildcards standing for any run of word characters."""
        longest = max(WILD.split(p), key=len)
        rx = re.compile(re.escape(WILD.sub('\x00', p)).replace('\x00', r'\w*') + '$')
        return any(rx.match(w) for w in self.words if longest in w)

    def python(self, f):
        if f not in self._python:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                try:
                    self._python[f] = _python_definitions(ast.parse(self.texts.get(f, '')))
                except SyntaxError:
                    self._python[f] = (set(), {})
        return self._python[f]

    def defines(self, f, name, owner=None):
        """Whether file `f` defines `name` (as a member of class `owner`, for Python: also an
        attribute the class reads with `getattr(self, 'name'`, the node's injection protocol)."""
        if _ext(f) == 'py':
            names, members = self.python(f)
            pool = members.get(owner, set()) if owner else names
            if '*' in name:
                rx = re.compile(re.escape(name).replace(r'\*', r'\w*') + '$')
                return any(rx.match(n) for n in pool)
            return name in pool or bool(owner and re.search(
                r'getattr\(\s*self\s*,\s*[\'"]%s[\'"]' % re.escape(name), self.texts.get(f, '')))
        if _ext(f) in ('msg', 'srv', 'action') and name == f.rsplit('/', 1)[-1].rsplit('.', 1)[0]:
            return True
        return any(rx.search(self.texts.get(f, '')) for rx in _definers(_ext(f), name))

    def chain(self, files, chain):
        """Whether one of `files` defines chain[0], and every later name as a member of the one
        before it where that is a Python class (else anywhere in the same file)."""
        for f in sorted(files):
            owner, ok = None, True
            for name in chain:
                if not self.defines(f, name, owner):
                    ok = False
                    break
                owner = name if _ext(f) == 'py' and name in self.python(f)[1] else None
            if ok:
                return True
        return False


@functools.lru_cache(maxsize=None)
def _definers(ext, name):
    n = re.escape(name).replace(r'\*', r'[\w$]*')
    return tuple(re.compile(p.format(n=n), re.M) for p in DEFINERS.get(ext, ()))


def extract(body):
    """Every citation of one memory file, in order: each backticked span outside a fenced
    block, and each path-shaped word inside one."""
    prose = re.sub(r'^```[^\n]*\n.*?^```', '', body, flags=re.S | re.M)
    out = [m.strip() for m in re.findall(r'`([^`\n]+)`', prose) if m.strip()]
    for blk in re.findall(r'^```[^\n]*\n(.*?)^```', body, re.S | re.M):
        out += [w for w in re.findall(r'[\w\-./*]+', blk) if '/' in w and w[0] not in '-/' and re.search(r'\w', w)]
    return out


def resolve(span, idx):
    """[(form, problem)] for one citation span: what each thing it cites is, and why that does
    not resolve (None when it does). Empty when the span cites nothing."""
    tag = re.fullmatch(r'<([A-Za-z][\w\-.]*)(?:\s[^<>]*)?/?>', span)  # an HTML or JSX tag: `<Icon name>`
    if tag:
        return [('tag', None if idx.named('<' + tag.group(1)) else 'is named nowhere in the code')]
    span = re.sub(r'<[^<>\n]*>', '<x>', span)  # a placeholder is one wildcard, spaces and all
    if '::' in span and not span.startswith(('::', '[')) and not re.match(r'\.[\w]+-', span):  # not CSS `.a-b::after`
        return [_symbol(span, idx)]
    m = HTTP.match(span)
    if m:
        return [_http_route(m.group(0).split()[0], m.group(1), idx)]
    call = re.match(r'([\w$./]+)\(', span)
    out = [_word(call.group(1) if call else span.split()[0], idx)]
    for w in span.split()[1:]:  # a command's path-shaped arguments
        w = w.strip('"\'(),;')
        w = w[2:] if w.startswith('./') else w
        if re.fullmatch(r'[\w\-./*]+', w) and not w.startswith('-') and (
                ('/' in w and w.split('/')[0] in idx.dirnames) or _ext(w) in SOURCE_EXT):
            out.append(_path(w, idx))
    return [r for r in out if r[0]]


def _symbol(span, idx):
    left, right = span.split('::', 1)
    left = left.split()[-1] if left.split() else ''
    names = [x for x in re.split(r'::|\.', re.split(r'[\s(]', right, 1)[0]) if x]
    if not left or not names:
        return None, None
    files = idx.module(left)
    if not files and IDENT.fullmatch(left) and left[:1].isupper():
        files, names = idx.classes.get(left, set()), [left] + names
    if not files:
        return 'file::symbol', '%r names no repository file' % left
    if not idx.chain(files, names):
        return 'file::symbol', '%s is not defined in %s' % ('.'.join(names), ', '.join(sorted(files)[:2]))
    return 'file::symbol', None


def _route(path, idx):
    """A ROS name, an HTTP route or a container path; `a|b` in a segment is either."""
    if not re.search(r'[A-Za-z]', WILD.sub('', path)):
        return None, None
    m = re.search(r'[\w\-]+(?:\|[\w\-]+)+', path)
    paths = [path[:m.start()] + alt + path[m.end():] for alt in m.group(0).split('|')] if m else [path]
    missing = [p for p in paths if not (idx.route(p) or (p.count('/') == 1 and p[1:] in idx.words))]
    return 'route/topic', None if not missing else '%s: named nowhere in the code' % missing


def _http_route(method, path, idx):
    """`METHOD /route`: served by a server in the code; `{a|b}` or `a|b` in a segment is each."""
    m = re.search(r'\{?([\w\-]+(?:\|[\w\-]+)+)\}?', path)
    paths = [path[:m.start()] + alt + path[m.end():] for alt in m.group(1).split('|')] if m else [path]
    missing = [p for p in paths if not idx.serves(method, p)]
    return 'HTTP route', None if not missing else '%s: no server declares %s' % (missing, method)


def _word(word, idx):
    """One word of a span: a name, a dotted reference, a path, a route or a literal."""
    word = word[2:] if word.startswith('./') else word
    word = re.sub(r'\((?:\+[^)]*|"[^"]*")?\)$|[,;:]$', '', word)  # f(), @app.on_event("startup"), x.gz(+.sha256)
    if word.startswith('$'):  # a shell, PowerShell or nginx variable: $NAME, ${NAME:-x}, $global:NAME
        word = re.sub(r'^\$\{?(?:global:)?([\w*]+).*', r'\1', word)
    if re.fullmatch(r'/?[\w.]+=.*', word):  # NAME=value, module.NAME=value, /topic=value
        word = word.split('=')[0]
    word = re.sub(r'(?<=[\w*])(?:\[[^\]]*\]|\(\d+\))$', '', word)  # NAME['key'], NAME(7)
    if not word or NOT_CODE.fullmatch(word):
        return None, None
    if re.search(r'\{[^{}]*,[^{}]*\}', word):  # `dir/{a,b}.py`: every expansion, unless the code spells it so
        if idx.named(word):
            return 'path pattern', None
        results = [_word(x, idx) for x in fence._brace(word)]
        bad = [p for _, p in results if p]
        return (results[0][0], '; '.join(bad) or None) if results[0][0] else (None, None)
    if word.startswith('/'):
        return _route(word, idx) if re.fullmatch(r'/[\w\-./{}<>…*:|]+', word) else (None, None)
    m = re.fullmatch(r'((?:[\w\-]+/)*)([A-Za-z_]\w*)((?:\.[A-Za-z_][\w*]*)+)', word)
    if m and not idx.path(word):
        return _dotted(m.group(1) + m.group(2), m.group(3)[1:].split('.'), word, idx)
    if re.fullmatch(r'[\w\-./*<>{}…]+', word) and ('/' in word or _ext(word)) and word[0] != '-' \
            and not re.fullmatch(r'\.[a-z]+-[\w\-]+', word):
        return _path(word, idx)
    if IDENT.fullmatch(word):
        return 'name', None if idx.word(word) else 'is not a word of the code'
    if re.fullmatch(r'\w*(?:[*…]|<[^<>]+>)[\w*<>…]*', word) and re.search(r'[A-Za-z]{2}', WILD.sub('', word)):
        return 'name pattern', None if idx.word_pattern(word) else 'no word of the code matches'
    named = _literal(word)
    if named:
        return 'literal', None if any(idx.named(x) for x in named) else 'is named nowhere in the code'
    return None, None


def _dotted(head, rest, word, idx):
    """`module.symbol`, `dir/module.symbol`, `Class.member`, or an object path (`taskStatus.robotProfile`).
    A module- or class-shaped citation that the code spells as a member of something else
    (`supabase.auth.admin.create_user`, `state.auth.hfUsername`) or as a string key
    (`'robot.keyMismatch'`) is that object path; a comment's `see module.symbol` proves nothing."""
    name = head.rsplit('/', 1)[-1]
    if '/' not in head and name[:1].isupper() and not name.isupper() and name in idx.classes:
        if idx.chain(idx.classes[name], [name] + rest):
            return 'Class.member', None
        if idx.attribute(word):
            return 'object.path', None
        return 'Class.member', '%s is not a member of %s' % ('.'.join(rest), name)
    if _ext(word) in SOURCE_EXT | ARTIFACT_EXT and '*' not in word:
        return _path(word, idx)
    files = idx.module(head) if '/' in head else idx.stems.get(head, set())
    if files:
        if idx.chain(files, rest):
            return 'module.symbol', None
        if idx.attribute(word):
            return 'object.path', None
        return 'module.symbol', '%s is not defined in %s' % ('.'.join(rest), ', '.join(sorted(files)[:2]))
    missing = [p for p in [name] + rest if not (idx.word_pattern(p) if '*' in p else idx.word(p))]
    return 'object.path', '%s: not a word of the code' % missing if missing else None


def _literal(word):
    """The strings a code-shaped word must be found as: a flag (`--skip-deploys`, `-InstallRoot`),
    a decorator or package (`@modal.method`, `@noble/ciphers`), a hyphenated name (a header, a
    PowerShell command, a CSS class or variable, an image), a quoted value, a `[TAG]`, `a|b`
    alternatives, a version pin, an image, a URL or a storage key; None for any other shape (an
    expression, a JSON shape)."""
    m = re.fullmatch(r'(-{1,2}[A-Za-z][\w.\-]*)(?:=.*)?', word)
    if m:
        return [m.group(1), '$' + m.group(1).lstrip('-')] if not word.startswith('--') else [m.group(1)]
    if re.fullmatch(r'@[\w.\-/]+', word) or re.fullmatch(r'\.?[A-Za-z][\w]*(?:-[\w]+)+', word):
        return [word]
    m = re.fullmatch(r'([\'"])([^\'"\s]*[A-Za-z][^\'"\s]*)\1', word)
    if m:
        return [m.group(2)]
    if re.fullmatch(r'\[[A-Z][A-Za-z]+:?\]', word):
        return [word]
    if re.fullmatch(r'[\w\-.]+(?:\|[\w\-.]+)+', word):
        return None if any(not p for p in word.split('|')) else word.split('|')
    if re.fullmatch(r'[\w\-.]+(?:\[[\w,]+\])?(?:[=<>~!]=|[<>])[\w.*]+(?:,[<>=!~]+[\w.*]+)*', word):
        return [word]  # a version pin: `pupil-apriltags==1.0.4`, `scipy>=1.14.0,<1.18`
    if re.fullmatch(r'[\w.\-/]+:(?=[\w.\-]*[A-Za-z])(?=[\w.\-]*[\d.\-])[\w.\-]+|[a-z]+://[\w.\-:/]+|\w+(?::[\w\-]+){2,}',
                    word):
        return [word]  # an image (`python:3.12.14-slim`), a URL, a storage key (`edubotics:workshop:theme`)
    return None


def _path(word, idx):
    """A path: a tracked file or directory, a pattern, a ROS type, a shorthand or a run-time file."""
    if re.fullmatch(r'\.[\w\-]+|v\d+(?:\.(?:\d+|[xXN*]))+', word):  # an extension or attribute; a version
        return None, None
    t = word.rstrip('/')
    if WILD.search(t):  # a source-file pattern must match tracked files; any other may be named by the code
        ok = idx.glob(t) or (_ext(t) not in SOURCE_EXT and idx.literal(t))
        return 'path pattern', None if ok else 'matches no tracked path and is named nowhere in the code'
    if idx.path(t) or (not _ext(t) and idx.module(t)):
        return 'path', None
    m = ROS_TYPE.fullmatch(t)
    if m:
        rx = re.compile(r'(?:^|/)%s/(?:msg|srv|action)/%s\.(?:msg|srv|action)$' % m.groups())
        ok = any(rx.search(f) for f in idx.files) or idx.literal(t)
        return 'ROS type', None if ok else 'no interface file and named nowhere in the code'
    if _ext(t) in SOURCE_EXT:
        return 'path', 'is not a tracked file or directory'
    alts = _alternatives(t, idx)
    if alts:
        missing = [a for a in alts if not (idx.path(a) or idx.word(a) or idx.literal(a))]
        return 'alternatives', None if not missing else '%s resolve to nothing' % missing
    if not _ext(t):  # `session/signedOut`, `pi_agent/VERSION`: named whole in the code
        return 'path', None if idx.literal(t) else 'is not a tracked path and named nowhere in the code'
    ok = idx.literal(t) or all(idx.literal(seg) for seg in t.split('/'))  # or composed: SUBDIR + FILE
    return 'artifact', None if ok else 'is neither tracked nor named in the code'


def _alternatives(t, idx):
    """The names a shorthand stands for: `DOCKERHUB_USERNAME/TOKEN`, `get_current_profile/_teacher`,
    `PRE/POST_STEPS_ALLOWED`, `apriltags.pdf/.png`, `EDUBOTICS_COLLISION_EFFORT_J1..J5`; else None."""
    parts = re.split(r'/|\.\.(?=\w)', t)
    if len(parts) < 2 or parts[0].startswith('.') or not all(re.fullmatch(r'\.?[\w.]+', p) for p in parts) \
            or parts[0] in idx.dirnames:
        return None
    if not any('_' in p or p.startswith('.') for p in parts):
        return None
    full = max(parts, key=len)
    out = []
    for p in parts:
        if p.startswith('.'):
            out.append(full.rsplit('.', 1)[0] + p)
        elif p.startswith('_') and not full.startswith('_'):
            out.append('_'.join(full.split('_')[:-p.count('_')]) + p)
        else:
            out.append(p)
    return out


def memory_bodies(repo=fence.REPO):
    root, rules = fence.load_memory(repo)
    bodies = {'CLAUDE.md': root}
    bodies.update({'.claude/rules/' + name: body for name, (_, _, body) in rules.items()})
    return bodies


def audit(bodies, idx):
    """(per form its number of citations, {(file, span): [problem, …]} for what does not resolve,
    {(file, span): times cited})."""
    forms, problems, counts = collections.Counter(), {}, collections.Counter()
    for where, body in bodies.items():
        for span in extract(body):
            counts[where, span] += 1
            for form, problem in resolve(span, idx):
                forms[form] += 1
                if problem:
                    problems.setdefault((where, span), []).append('%s %s' % (form, problem))
    return forms, problems, counts


def load_exemptions(path=EXEMPTIONS):
    return json.loads(path.read_text(encoding='utf-8'))['exemptions']


def unexempted(problems, exemptions):
    keys = {(e['file'], e['citation']) for e in exemptions}
    return ['%s: `%s`: %s' % (w, s, '; '.join(p)) for (w, s), p in sorted(problems.items()) if (w, s) not in keys]


def exemption_problems(exemptions, problems, counts, idx):
    """Why each exemption is wrong: a malformed entry, a duplicate, a citation the file no longer
    makes or makes a different number of times, one that resolves now, an `elsewhere` whose
    words left the code."""
    out, seen = [], set()
    for e in exemptions:
        key = (e.get('file'), e.get('citation'))
        label = '%s: `%s`' % key
        if set(e) != {'file', 'citation', 'count', 'kind', 'reason'} or e['kind'] not in KINDS \
                or not str(e['reason']).strip():
            out.append('%s: needs exactly file, citation, count, a kind of %s and a reason' % (label, sorted(KINDS)))
            continue
        if key in seen:
            out.append('%s: listed twice' % label)
        seen.add(key)
        if counts.get(key, 0) != e['count']:
            out.append('%s: cited %d time(s), the entry says %d: review every use' % (label, counts.get(key, 0),
                                                                                     e['count']))
        elif key not in problems:
            out.append('%s: resolves now; delete the entry (or, for an absent thing, fix the memory: it exists)'
                       % label)
        if e['kind'] == 'elsewhere':
            gone = [w for w in re.findall(r'[A-Za-z_]\w+', e['citation']) if not idx.word(w)]
            if gone:
                out.append('%s: %s no longer in the code' % (label, gone))
    return out


def blind_forms(forms):
    """The forms read fewer times than their floor: (form, times read, floor)."""
    return [(f, forms.get(f, 0), n) for f, n in sorted(FLOORS.items()) if forms.get(f, 0) < n]


@functools.lru_cache(maxsize=None)
def repository_index():
    return Index(fence.REPO, tuple(fence._tracked_files()))


class TheMemoryCitesWhatExists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = repository_index()
        cls.forms, cls.problems, cls.counts = audit(memory_bodies(), cls.idx)
        cls.exemptions = load_exemptions()

    def test_every_citation_resolves_or_is_an_exemption(self):
        bad = unexempted(self.problems, self.exemptions)
        self.assertEqual(bad, [], '%d citation(s) name nothing in the repository; fix the memory (the code '
                                  'wins) or, for a deliberate one, add an entry to %s:\n  %s'
                         % (len(bad), EXEMPTIONS.name, '\n  '.join(bad)))

    def test_every_exemption_is_still_needed(self):
        bad = exemption_problems(self.exemptions, self.problems, self.counts, self.idx)
        self.assertEqual(bad, [], '\n  '.join(bad))

    def test_every_form_is_still_read(self):
        self.assertEqual(blind_forms(self.forms), [], dict(self.forms))

    def test_every_form_has_a_floor(self):
        self.assertEqual(set(self.forms) - set(FLOORS), set())


class TheFenceCatchesAStaleCitation(unittest.TestCase):
    """Planted citations against the real repository: each stale form fails, each live one holds."""

    @classmethod
    def setUpClass(cls):
        cls.idx = repository_index()

    def problems(self, span):
        return [p for _, p in resolve(span, self.idx) if p]

    def test_live_citations_resolve(self):
        for span in ('robotis_ai_setup/gui/app/gui_app.py', 'physical_ai_tools/physical_ai_server/', 'ci.yml',
                     'gui_app.py::_on_cameras_changed', 'scene_fixture.HANDHELD_BOARD', 'ci.yml::react-tests',
                     'entrypoint_omx.sh::disable_torque()', 'wsl_distro_state.ps1::Resolve-UnregisterPermission',
                     '.iss::IsRebootRequired', 'Greifobjekt.typeNameFor', 'Launcher.INPUT_DE',
                     'features/piAuth::piLoginOf', 'utils/trajectoryIdentity.js::normalizeTrajectory',
                     'DataManager._settle_interrupted_session', 'DataManager._record_rule', 'TaskStatus.robot_profile',
                     "daten/texts_de.MERGE_CHECK_LABELS_DE['scene_camera']", 'robot.keyMismatch',
                     'auth.admin.create_user', 'EDUBOTICS_HF_TOKEN_KEY', 'JOINT_SIGNS', '$DISK_MISSING_*',
                     '/edubotics/activation_state', 'POST /trainings/start', 'POST /auth/session|claim|logout',
                     'std_msgs/String', 'tests/test_native_*.py', 'ros2_control.xacro', 'calibration/camera_only.json',
                     'native/engine/compat_ros/rclpy/{executors,callback_groups,task,waitable}.py',
                     'DOCKERHUB_USERNAME/TOKEN', 'EDUBOTICS_COLLISION_EFFORT_J1..J5', '--skip-deploys',
                     'pupil-apriltags==1.0.4', 'physical_ai_tools/**/scene_fixture.py', 'PATCH /workflows',
                     'POST /v1/infer', 'GET /api/system/update/check', 'POST …/arm', 'POST <cloud>/pi/tickets',
                     'POST /trainings/worker/{training_id}/{attempt}/{start|upload-url|ckpt-done|ckpt-bad|finish}',
                     '<Icon name="loading">', '<section>'):
            with self.subTest(span=span):
                self.assertEqual(self.problems(span), [])

    def test_stale_citations_fail(self):
        for span in ('robotis_ai_setup/gui/app/no_such_module.py', 'physical_ai_tools/no_such_dir/',
                     'no_such_module.py', 'tests/test_no_such_*.py', 'gui_app.py::_no_such_handler',
                     'scene_fixture.NO_SUCH_BOARD', 'DataManager.no_such_method', 'TaskStatus.no_such_field',
                     'utils/piMode.js::noSuchExport', 'features/piAuth::noSuchExport', 'ci.yml::no-such-job',
                     'EDUBOTICS_NO_SUCH_KNOB', 'no_such_helper()', '/edubotics/no_such_topic',
                     '/edubotics/activation', 'POST /trainings/no-such-route', 'NO_SUCH_PREFIX_*', '--no-such-flag',
                     'native/engine/compat_ros/rclpy/{executors,no_such_part}.py', 'DOCKERHUB_USERNAME/NO_SUCH_PART',
                     'get_current_profile/_lock', 'pupil-apriltags==9.9.9', '$NO_SUCH_SHELL_VAR', 'std_msgs/NoSuchType',
                     'v1_no_such_module.py', 'physical_ai_tools/**/no_such_file.py', 'no_such_record.json',
                     'calibration/no_such_record.json', 'nosuchdir/nosuchfile.json', 'meta/<name>/no_such_record.json',
                     'physical_ai_tools/**/gui_app.py', 'POST /trainings', 'GET /trainings/worker',
                     'GET /me/no-such-route', 'POST /trainings/{id}', 'GET /nosuchproxy/me', '/api/system/cameras',
                     '<NoSuchTag>', '<NoSuchTag prop="x">', 'datasetEditorX/hooks/useEpisodePlayer',
                     'POST …/no-such-action', 'GET /trainings/no-such-literal', 'POST /api/system/trainings/start',
                     'GET /trainings/gui_app'):
            with self.subTest(span=span):
                self.assertNotEqual(self.problems(span), [])

    def test_a_name_only_a_comment_names_is_stale(self):
        """workflow_manager.py's comment still says `unreachable_blocks`; the code returns
        {block_id, message} and StartWorkflow.srv answers unreachable_block_ids / unreachable_messages."""
        self.assertNotEqual(self.problems('unreachable_blocks'), [])
        self.assertEqual(self.problems('unreachable_block_ids'), [])

    def test_comments_are_stripped_and_strings_kept(self):
        for path, text, kept, gone in (
                ('m.py', "x = '# s'  # t\n# u\ny = 1\n", ("'# s'", 'y = 1'), ('t', 'u')),
                ('m.js', "// a\nconst b = '// c';\n  /* d\n   d2 */\nconst e = 'src/**/*.css';\n{/* j */}\n",
                 ("'// c'", "'src/**/*.css'"), ('a', 'd', 'd2', 'j')),
                ('m.sh', 'echo "#k" # l\n  # m\nn=1\n', ('"#k"', 'n=1'), ('m',)),
                ('m.sql', "-- p\n/* r\n r2 */\nselect 'q--' from s;\n", ("'q--'", 'from s'), ('p', 'r', 'r2')),
                ('m.ps1', '<# v\nw #>\n$x = 1 # y\n# z\n', ('$x = 1',), ('v', 'w', 'z')),
                ('m.xml', '<a/><!-- b --><c/>\n', ('<a/>', '<c/>'), ('b',)),
                ('m.iss', '; d\n// e\nName: "{app}"\n', ('{app}',), ('d', 'e'))):
            with self.subTest(path=path):
                out = strip_comments(path, text)
                self.assertEqual(out.count('\n'), text.count('\n'), 'line numbers stay')
                for k in kept:
                    self.assertIn(k, out)
                for g in gone:
                    self.assertNotRegex(out, r'(?<![\w$])%s(?![\w$])' % g)

    def test_a_definition_in_a_comment_is_none(self):
        idx = Index(fence.REPO, ())
        for path, text in (('m.js', '// export function oldName() {}\nexport function newName() {}\n'),
                           ('m.sh', '# oldName() {\nnewName() {\n'),
                           ('m.sql', '-- create function oldName()\ncreate function newName()\n')):
            idx.texts[path] = strip_comments(path, text)
            with self.subTest(path=path):
                self.assertFalse(idx.defines(path, 'oldName'))
                self.assertTrue(idx.defines(path, 'newName'))

    def test_a_citation_a_code_comment_echoes_is_still_stale(self):
        """wsl_distro_state.ps1's comment still names `wsl_bridge.py::lxss_disk_path`, a twin that never
        reached main: a comment proves nothing."""
        for span in ('wsl_bridge.lxss_disk_path', 'wsl_bridge.py::lxss_disk_path'):
            with self.subTest(span=span):
                self.assertNotEqual(self.problems(span), [])

    def test_a_name_is_cited_where_it_is_defined_not_where_it_is_imported(self):
        """RunControls.jsx imports normalizeTrajectory from utils/trajectoryIdentity.js, which defines it;
        physical_ai_server.py imports DataManager from data_manager.py."""
        for span in ('RunControls.normalizeTrajectory', 'RunControls.jsx::normalizeTrajectory',
                     'physical_ai_server.DataManager', 'physical_ai_server.py::DataManager'):
            with self.subTest(span=span):
                self.assertNotEqual(self.problems(span), [])
        self.assertEqual(self.problems('trajectoryIdentity.normalizeTrajectory'), [])
        self.assertEqual(self.problems('data_manager.DataManager'), [])

    def test_what_a_python_module_defines(self):
        idx = Index(fence.REPO, ())
        idx.texts['m.py'] = ('from a import B\nX = 1\nclass C:\n    y = 2\n    def f(self):\n        z = 3\n'
                             '        self.w = 4\n        return getattr(self, \'inj\', None)\n'
                             'def g(self):\n    self.q = 5\nclass D:\n    def h(self):\n        pass\n')
        for name, owner, defined in (('X', None, True), ('C', None, True), ('y', 'C', True), ('f', 'C', True),
                                     ('w', 'C', True), ('inj', 'C', True), ('z', None, False), ('z', 'C', False),
                                     ('X', 'C', False), ('B', None, False), ('inj', None, False), ('q', None, False),
                                     ('h', 'C', False), ('h', 'D', True)):
            with self.subTest(name=name, owner=owner):
                self.assertEqual(idx.defines('m.py', name, owner), defined)

    def test_a_member_is_held_to_its_own_class(self):
        idx = Index(fence.REPO, ())
        idx.texts['m.py'] = 'class A:\n    def a(self):\n        pass\nclass B:\n    def b(self):\n        pass\n'
        for chain, defined in ((['A', 'a'], True), (['B', 'b'], True), (['A', 'b'], False), (['B', 'a'], False)):
            with self.subTest(chain=chain):
                self.assertEqual(idx.chain({'m.py'}, chain), defined)

    def test_a_member_of_another_object_or_a_key_is_not_a_comment(self):
        idx = Index(fence.REPO, ())
        idx.blob = (b"x = supabase.auth.admin.create_user(u)\n# see scene_fixture.OLD_BOARD\n"
                    b"t = hfCopy('robot.keyMismatch')\n")
        for dotted, spelled in (('auth.admin.create_user', True), ('robot.keyMismatch', True),
                                ('scene_fixture.OLD_BOARD', False), ('auth.admin.create', False)):
            with self.subTest(dotted=dotted):
                self.assertEqual(idx.attribute(dotted), spelled)

    def test_spans_and_fenced_paths_are_read(self):
        body = 'A `gui_app.py` span.\n```bash\nshellcheck robotis_ai_setup/docker/build-images.sh `x`\n```\n'
        self.assertEqual(extract(body), ['gui_app.py', 'robotis_ai_setup/docker/build-images.sh'])

    def test_a_blind_reader_fails_the_floors(self):
        self.assertEqual(len(blind_forms(collections.Counter())), len(FLOORS))
        self.assertEqual(blind_forms(collections.Counter(FLOORS)), [])

    def test_the_fence_never_proves_a_citation_with_its_own_text(self):
        self.assertFalse(set(FENCE_FILES) & set(self.idx.texts))
        self.assertNotIn(EXEMPTIONS.relative_to(fence.REPO).as_posix(), self.idx.texts)
        self.assertFalse(self.idx.word('EDUBOTICS_NO_SUCH_KNOB'))


class TheExemptionsAreHeldToo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = repository_index()
        cls.bodies = {'x.md': 'Deleted: `no_such_module.py`. Kept: `gui_app.py`. Again `no_such_module.py`.'}
        _, cls.problems, cls.counts = audit(cls.bodies, cls.idx)
        cls.entry = {'file': 'x.md', 'citation': 'no_such_module.py', 'count': 2, 'kind': 'absent',
                     'reason': 'the memory names it as deleted'}

    def test_a_negative_citation_needs_its_entry(self):
        self.assertEqual(len(unexempted(self.problems, [])), 1)
        self.assertEqual(unexempted(self.problems, [self.entry]), [])
        self.assertEqual(exemption_problems([self.entry], self.problems, self.counts, self.idx), [])

    def test_a_stale_entry_fails(self):
        for change, why in ((dict(citation='gui_app.py'), 'resolves now'), (dict(count=1), 'cited 2 time'),
                            (dict(file='y.md'), 'cited 0 time'), (dict(kind='gone'), 'needs exactly'),
                            (dict(reason=' '), 'needs exactly')):
            entry = dict(self.entry, **change)
            if 'citation' in change:
                entry['count'] = 1
            with self.subTest(change=change):
                bad = exemption_problems([entry], self.problems, self.counts, self.idx)
                self.assertTrue(any(why in b for b in bad), bad)
        bad = exemption_problems([self.entry, self.entry], self.problems, self.counts, self.idx)
        self.assertTrue(any('listed twice' in b for b in bad), bad)

    def test_an_entry_exempts_its_own_file_only(self):
        _, problems, _ = audit(dict(self.bodies, **{'y.md': 'Also `no_such_module.py`.'}), self.idx)
        self.assertEqual([b.split(':')[0] for b in unexempted(problems, [self.entry])], ['y.md'])

    def test_an_elsewhere_entry_needs_its_words_in_the_code(self):
        bodies = {'x.md': '`auth.users.raw_app_meta_data` and `auth.users.no_such_column_anywhere`'}
        _, problems, counts = audit(bodies, self.idx)
        entries = [{'file': 'x.md', 'citation': c, 'count': 1, 'kind': 'elsewhere', 'reason': 'a column'}
                   for c in ('auth.users.raw_app_meta_data', 'auth.users.no_such_column_anywhere')]
        bad = exemption_problems(entries, problems, counts, self.idx)
        self.assertEqual(len(bad), 1, bad)
        self.assertIn('no_such_column_anywhere', bad[0])


if __name__ == '__main__':
    unittest.main()
