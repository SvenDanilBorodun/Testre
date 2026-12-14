# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Show or accept a change to the project memory (CLAUDE.md + .claude/rules/).

    python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py            # what differs
    python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "why"

`--accept` rewrites robotis_ai_setup/tests/fixtures/claude_md_snapshot.json from the
memory as it is now and appends the reason, so the change shows in review next to
the text diff. Run the fences (tests/test_claude_md_system.py and
tests/test_claude_md_citations.py) first: accepting never fixes a budget, a dead
glob, a rule that misses the code it names or a citation that names nothing.
"""
import datetime
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('claude_md_fence', HERE.parent / 'test_claude_md_system.py')
fence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fence)


def main(argv):
    snap_doc = json.loads(fence.SNAPSHOT.read_text(encoding='utf-8')) if fence.SNAPSHOT.exists() else {
        'files': {}, 'accepted': []}
    root_text, rules = fence.load_memory()
    cur = fence.current_snapshot(root_text, rules)
    diff = fence.describe_difference(snap_doc['files'], cur)
    if len(argv) >= 2 and argv[0] == '--accept' and argv[1].strip():
        snap_doc['files'] = cur
        snap_doc.setdefault('accepted', []).append({
            'date': datetime.date.today().isoformat(), 'reason': argv[1].strip(), 'changes': diff})
        fence.SNAPSHOT.write_text(json.dumps(snap_doc, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        print('accepted: %d difference(s)' % len(diff))
        return 0
    if argv:
        print(__doc__)
        return 2
    print('\n'.join(diff) if diff else 'the memory equals its snapshot')
    return 1 if diff else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
