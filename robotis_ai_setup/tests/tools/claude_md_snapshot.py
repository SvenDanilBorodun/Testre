# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Show or accept a change to the project memory (CLAUDE.md + .claude/rules/).

    python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py            # what differs
    python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "why"

`--accept` rewrites robotis_ai_setup/tests/fixtures/claude_md_snapshot.json (`files`: per
memory file its paths, mentions and ordered line hashes) from the memory as it is now and
writes the reason as ONE new file, fixtures/claude_md_accepts/<date>-<8 hex>.json
({date, reason, changes}), so the reason shows in review next to the text diff. Reasons are
files, never one shared array (an appended array conflicted on every two branches, E2E-06).
Every line of a memory file is hashed, blank lines included (test_claude_md_system._rule_lines),
so a line edit merges like the text it fences (VM-3). A structural change can still conflict
once where the text merges: an append after a frontmatter list's last glob against an edit of
the glob before it (JSON's last element carries no comma), or two new rule files adjacent in
sort order (RVM-1, measured). The snapshot is derived data: on such a conflict take either side
of the snapshot and run `--accept`, which regenerates it from the merged memory; the tool
refuses a snapshot that does not parse, or a memory file with conflict markers, with exit 2
and that instruction. The reasons up to 2026-12-15 are
fixtures/claude_md_accepts/0000-archive-to-2026-12-15.json; a snapshot that still carries
the old `accepted` array (a branch from before) has every entry the archive lacks written
as a file of its own. Such a branch conflicts once on the snapshot when it takes in `main`:
take the BRANCH's side of the snapshot (its `accepted` array holds its reasons), then run
`--accept`, which writes those reasons as files and the hashes from the merged memory.
Run the fences (tests/test_claude_md_system.py and
tests/test_claude_md_citations.py) first: accepting never fixes a budget, a dead glob, a
rule that misses the code it names or a citation that names nothing.
"""
import datetime
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('claude_md_fence', HERE.parent / 'test_claude_md_system.py')
fence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fence)

ACCEPTS = fence.ACCEPTS
ARCHIVE = fence.ACCEPT_ARCHIVE
# A line git writes into a file it could not merge: `<<<<<<< ours`, `||||||| base` (diff3),
# `>>>>>>> theirs`. The `=======` between them is no marker of its own: Markdown may hold it.
CONFLICT_MARKER = re.compile(r'^(<{7}|\|{7}|>{7})(?: |$)', re.M)


def accept_name(entry):
    """`<date>-<the first 8 hex of the sha256 of the reason and the changes>.json`."""
    digest = hashlib.sha256(json.dumps([entry['reason'], entry['changes']], ensure_ascii=False)
                            .encode('utf-8')).hexdigest()[:8]
    return '%s-%s.json' % (entry['date'], digest)


def _write_entry(accepts, entry):
    accepts.mkdir(parents=True, exist_ok=True)
    path = accepts / accept_name(entry)
    path.write_text(json.dumps(entry, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    return path


def main(argv, repo=None, snapshot=None, accepts=None, archive=None):
    repo = fence.REPO if repo is None else Path(repo)
    snapshot = fence.SNAPSHOT if snapshot is None else Path(snapshot)
    accepts = ACCEPTS if accepts is None else Path(accepts)
    archive = ARCHIVE if archive is None else Path(archive)
    memory = [repo / 'CLAUDE.md'] + sorted((repo / '.claude' / 'rules').glob('*.md'))
    marked = [str(p.relative_to(repo)) for p in memory if CONFLICT_MARKER.search(p.read_text(encoding='utf-8'))]
    if marked:
        print('conflict markers in %s: resolve the memory file(s) first, then run --accept again.'
              % ', '.join(marked), file=sys.stderr)
        return 2
    snap_doc = {'files': {}}
    if snapshot.exists():
        text = snapshot.read_text(encoding='utf-8')
        try:
            snap_doc = json.loads(text)
        except ValueError:
            why = ' (a merge left conflict markers in it)' if CONFLICT_MARKER.search(text) else ''
            print('%s does not parse%s. The snapshot is derived from the memory: take either side of it '
                  '(git checkout --ours -- <path>, or --theirs; a branch from before 2026-12-15 takes the side '
                  'whose snapshot still carries an `accepted` array), then run --accept "<why>", which '
                  'regenerates it from the merged memory.' % (snapshot.name, why), file=sys.stderr)
            return 2
    root_text, rules = fence.load_memory(repo)
    cur = fence.current_snapshot(root_text, rules)
    diff = fence.describe_difference(snap_doc['files'], cur)
    if len(argv) == 2 and argv[0] == '--accept' and argv[1].strip():
        archived = json.loads(archive.read_text(encoding='utf-8')) if archive.exists() else []
        for entry in snap_doc.get('accepted', []):
            if entry not in archived:
                _write_entry(accepts, entry)
        path = _write_entry(accepts, {'date': datetime.date.today().isoformat(), 'reason': argv[1].strip(),
                                      'changes': diff})
        snapshot.write_text(json.dumps({'files': cur}, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        print('accepted: %d difference(s); the reason is %s' % (len(diff), path.name))
        return 0
    if argv:
        print(__doc__)
        return 2
    print('\n'.join(diff) if diff else 'the memory equals its snapshot')
    return 1 if diff else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
