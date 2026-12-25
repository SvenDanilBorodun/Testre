---
paths:
  - "CLAUDE.md"
  - ".claude/rules/*.md"
  - "robotis_ai_setup/tests/test_claude_md_*.py"
  - "robotis_ai_setup/tests/tools/claude_md_snapshot.py"
  - "robotis_ai_setup/tests/fixtures/claude_md_snapshot.json"
  - "robotis_ai_setup/tests/fixtures/claude_md_citation_exemptions.json"
---

# claude-memory

_What the tests ask of `CLAUDE.md` and the rule files. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

- **`robotis_ai_setup/tests/test_claude_md_system.py` holds the set whole:** the root `CLAUDE.md` under 40,000 characters (count characters, `wc -m` counts bytes in some shells), every rule file under 38,000 with frontmatter that YAML parses into a `paths:` list whose every glob matches a tracked file (and not most of the repository), every rule file in the index and every index row a file, every repository file a rule names (a path, a `module.symbol` or a distinctive name defined in the code) inside that rule's own `paths:` or its `mentions:`, and no line twice across the set.
- **`robotis_ai_setup/tests/test_claude_md_citations.py` holds every citation of the set to the code:** a path must be tracked, a symbol cited at a file, module or class DEFINED there (an import is no definition), a `METHOD /route` declared by a server, and a name, env var, ROS topic, route, flag or pin must occur in the code (tracked text outside `docs/`, `.claude/` and Markdown, read without its comments (Python: every comment; other languages: whole-line comments), so neither the memory nor a stale comment proves it; a name spelled only in a Python docstring still counts). A citation that names nothing on purpose (a file the line calls deleted, a dependency's function, a run-time file) is an entry of `robotis_ai_setup/tests/fixtures/claude_md_citation_exemptions.json` (exact span, its count in that file, kind, reason), which fails once the citation resolves or its count changes. `docs/KNOWN-ISSUES.md` and the changelog are not held: naming what is gone is their purpose.
- **The memory equals `robotis_ai_setup/tests/fixtures/claude_md_snapshot.json`** (per file: paths, mentions, ordered line hashes): after a deliberate change, run `python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "<why>"`, which writes the reason as one new file under `robotis_ai_setup/tests/fixtures/claude_md_accepts/`, so it shows beside the change and two branches never conflict on it. In a merge that conflicts on the snapshot: take the other side's file, then accept again.
- **The root file is nearly full.** A line there needs its room first: what only somebody needs who touches certain files goes into the rule file whose `paths:` cover them.
