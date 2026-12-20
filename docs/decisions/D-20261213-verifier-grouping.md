---
id: D-20261213-verifier-grouping
date: 2026-12-13
status: accepted
decided-by: owner
title: One verifier may check a group of small builds; big ones keep their own
amended-by: D-20261221-reverify-only-major-minor, D-20261221-final-verification-fewer-agents
---

# One verifier may check a group of small builds; big ones keep their own

## Context
The weekly usage limit reached 94 % on 2026-12-12.

## Options
- One verifier per build (before).
- Group small, related, low-risk builds under one verifier; every big, safety, security, deploy or wire-contract package keeps its own.
- The eight savings rules R1–R8.

## Decision
Owner, verbatim: "After the extreme, deep and precise builder is done, not a verify agent per build follows, but one verify agent takes a few builders' work, but this has to be wisely decided so we don't lose any quality of verification. So bigger packages still get their own extreme, deep and precise, zero trust verifier [...] Always Opus 5.5 X high agents only." R1–R8 were not adopted. Every agent worktree lives under `.claude/worktrees/<name>`.

## Consequences
Briefs name which packages share a verifier and why.

## Source
`DECISIONS-R1.md` (untracked, the main checkout's plan folder), „Owner answers 2026-12-13 (afternoon)".
