---
id: D-20261214-memory-truth-both-measures
date: 2026-12-14
status: accepted
decided-by: owner
title: Memory truth: a citation fence and a verifier check, both
amends: D-20261213-memory-upkeep-same-pr
---

# Memory truth: a citation fence and a verifier check, both

## Context
Memory lines named files and symbols that no longer existed.

## Options
- A fence only.
- A verifier check only.
- Both.

## Decision
Both: `robotis_ai_setup/tests/test_claude_md_citations.py` fails on a cited file or symbol that does not exist, and every verifier checks each memory line the package adds or touches against the code.

## Consequences
Amends the same-PR upkeep rule.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder); PR #159.
