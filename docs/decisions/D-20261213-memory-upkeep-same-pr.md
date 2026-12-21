---
id: D-20261213-memory-upkeep-same-pr
date: 2026-12-13
status: accepted
decided-by: owner
title: The memory is updated in the same pull request as the code
amended-by: D-20261214-memory-truth-both-measures
---

# The memory is updated in the same pull request as the code

## Context
The memory (CLAUDE.md, `.claude/rules/`, KNOWN-ISSUES, the changelog) is read by every later session and agent; a memory that lags the code misleads the next builder.

## Options
- Update the memory afterwards in batches.
- Update it in the same commit or pull request as each package.

## Decision
Every builder and fixer updates the memory in the same commit or pull request as the code it describes, and runs the memory fence and the snapshot accept with it.

## Consequences
Amended on 2026-12-14 by `D-20261214-memory-truth-both-measures`.

## Source
The owner's question of 2026-12-13 („After each package the claude.md and everything related will be updated on the go?"), answered yes.
