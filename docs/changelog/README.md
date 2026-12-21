# Changelog fragments

The dated story behind the memory's rules: why each rule exists, what it cost, the measurements
behind it. One file per entry, `docs/changelog/<YYYY-MM-DD>-<slug>.md`, whose first line is
`# <YYYY-MM-DD> — <title>`. The file names order the entries by day only (within one day they
sort by slug); `git log --diff-filter=A -- docs/changelog/` gives the order in which they landed.

One file per entry, because two branches that each add a story to one shared file conflict at
its top on every merge (E2E-06). `docs/CLAUDE-CHANGELOG.md` holds every story up to 2026-12-15
and is frozen: `robotis_ai_setup/tests/test_claude_md_snapshot_tool.py` pins it byte for byte
and holds every fragment's name and first line.
